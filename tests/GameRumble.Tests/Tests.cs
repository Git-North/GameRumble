// SPDX-License-Identifier: GPL-3.0-or-later
// Behaviour checks for the review fixes: log accounting and writer exit, toggle consistency, interval clamping.
// Why: the repo's own checks only read the source; these run it. Needs no mouse, VIIPER or Logitech software.
// [Claude Opus 5.5, 2026-12-04]
namespace Loupedeck.GameRumblePlugin
{
    using System;
    using System.Diagnostics;
    using System.IO;
    using System.Linq;
    using System.Security.Cryptography;
    using System.Threading;
    using System.Threading.Tasks;

    internal static class Tests
    {
        private static Int32 s_failed;

        private static void Check(Boolean ok, String what)
        {
            Console.WriteLine((ok ? "PASS " : "FAIL ") + what);
            if (!ok) s_failed++;
        }

        // Every file in a folder with its size, write time and content hash; "absent" when there is no folder.
        // [Claude Sonnet 5.6, 2026-12-23]
        private static String Snapshot(String folder)
        {
            if (!Directory.Exists(folder)) return "absent";
            return String.Join("\n", Directory.EnumerateFileSystemEntries(folder, "*", SearchOption.AllDirectories)
                .OrderBy(p => p, StringComparer.Ordinal)
                .Select(p => Directory.Exists(p) ? p : p + " " + new FileInfo(p).Length + " " + File.GetLastWriteTimeUtc(p).Ticks
                    + " " + Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(p)))));
        }

        // Runs the tests in a new temporary folder and fails if the plugin's real folder changed meanwhile. Why: they
        // write settings.json and delete rumble.log, which would destroy a user's own. [Claude Sonnet 5.6, 2026-12-23]
        private static Int32 Main()
        {
            // Read before the override, so this is the folder the installed plugin uses.
            var real = RumbleSettings.FolderPath;
            var before = Snapshot(real);
            var temp = Directory.CreateTempSubdirectory("gamerumble-tests-").FullName;
            RumbleSettings.FolderOverride = Path.Combine(temp, "GameRumbleHaptics");
            var used = Path.GetFullPath(RumbleSettings.FolderPath);
            if (!used.StartsWith(temp + Path.DirectorySeparatorChar, StringComparison.Ordinal))
            {
                Console.WriteLine("STOPPED: the settings folder is " + used + ", outside the temporary folder " + temp);
                return 2;
            }

            try
            {
                Run();
            }
            finally
            {
                RumbleLog.Flush();
                Check(Snapshot(real) == before, "the real settings folder did not change (close a running plugin first): " + real);
                try
                {
                    Directory.Delete(temp, true);
                }
                catch (IOException ex)
                {
                    Console.WriteLine("Could not delete " + temp + ": " + ex.Message);
                }
            }

            Console.WriteLine(s_failed == 0 ? "ALL PASSED" : s_failed + " FAILED");
            return s_failed == 0 ? 0 : 1;
        }

        // The behaviour checks themselves. Why separate: Main must check the real folder even when one of them throws.
        // [Claude Sonnet 5.6, 2026-12-23]
        private static void Run()
        {
            Directory.CreateDirectory(RumbleSettings.FolderPath);
            var log = Path.Combine(RumbleSettings.FolderPath, "rumble.log");
            File.WriteAllText(Path.Combine(RumbleSettings.FolderPath, "settings.json"),
                "{ \"Backend\": \"server\", \"ViiperPort\": 1, \"MinGapMs\": 500, \"AutoStart\": false }");

            // Interval clamping: a held rumble must not repeat faster than MinGapMs.
            var s = RumbleSettings.Load();
            Check(s.WeakIntervalMs >= 500 && s.MediumIntervalMs >= 500 && s.StrongIntervalMs >= 500,
                "intervals raised to MinGapMs (" + s.WeakIntervalMs + "/" + s.MediumIntervalMs + "/" + s.StrongIntervalMs + ")");

            // Logger: 8 threads x 1000 lines; every line is either written or counted as dropped.
            File.Delete(log);
            var sw = Stopwatch.StartNew();
            Parallel.For(0, 8, t => { for (var i = 0; i < 1000; i++) RumbleLog.Info("t" + t + " line " + i); });
            var callerMs = sw.ElapsedMilliseconds;
            RumbleLog.Flush();
            var lines = File.ReadAllLines(log);
            var written = lines.Count(l => l.Contains(" line "));
            var dropped = lines.Where(l => l.Contains("log lines were dropped")).Sum(l => Int32.Parse(l.Split(' ')[3]));
            Check(written + dropped == 8000, "8000 lines accounted for: " + written + " written, " + dropped + " dropped; callers took " + callerMs + " ms");
            Check(lines.All(l => l.Length > 24 && l[4] == '-'), "every line is whole (no interleaving)");

            // Writer thread ends when idle, then a new one starts for the next line.
            Thread.Sleep(3000);
            RumbleLog.Info("after idle");
            RumbleLog.Flush();
            Check(File.ReadAllText(log).Contains("after idle"), "logging works again after the writer exited");

            // Stop rumble: pulses stop while the game holds rumble, and the game's next change starts them again.
            // Fails if StopPulses leaves the timer running or blocks later rumble. [Claude Opus 5.5, 2026-12-09]
            var pulses = 0;
            var stopper = new RumbleBridge(s, _ => Interlocked.Increment(ref pulses));
            var feed = typeof(RumbleBridge).GetMethod("OnFeedback", System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance);
            feed.Invoke(stopper, new Object[] { (Byte)200, (Byte)0 });
            Thread.Sleep(1200);
            var beforeStop = Volatile.Read(ref pulses);
            stopper.StopPulses();
            Thread.Sleep(1200);
            var afterStop = Volatile.Read(ref pulses);
            feed.Invoke(stopper, new Object[] { (Byte)100, (Byte)0 });
            Thread.Sleep(1200);
            var resumed = Volatile.Read(ref pulses);
            stopper.Dispose();
            Check(beforeStop >= 2 && afterStop == beforeStop && resumed > afterStop,
                "Stop rumble: " + beforeStop + " pulses before, none while stopped, " + (resumed - afterStop) + " after the game's next change");

            // Toggle: concurrent presses must agree with the final state.
            var bridge = new RumbleBridge(s, _ => { });
            var results = new Boolean[41];
            Parallel.For(0, results.Length, i => results[i] = bridge.Toggle());
            var ons = results.Count(r => r);
            var offs = results.Length - ons;
            Check(ons - offs == (bridge.IsRunning ? 1 : 0), "toggle results (" + ons + " on, " + offs + " off) match final state " + bridge.IsRunning);
            bridge.Dispose();
            Check(!bridge.Toggle(), "toggle after Dispose reports off");
            ViiperPadTests.Run(Check);
        }
    }
}
