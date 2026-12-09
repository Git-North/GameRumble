// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;
    using System.Collections.Generic;
    using System.IO;
    using System.Text;
    using System.Threading;

    // Minimal file logger: %LOCALAPPDATA%\GameRumbleHaptics\rumble.log (rotated at 512 KB).
    // Independent of the SDK so it keeps working while the plugin is failing to start.
    //
    // Callers only queue the line; a short-lived writer thread appends batches to the file. Why: Info and Error are
    // called from libVIIPER's native callback thread and the pulse timer, which must not wait for the disk (once per
    // vibration change with VerboseLog on). The writer exits after IdleExitMs without lines, so no thread of ours
    // outlives the plugin. Flush writes what is queued, for Unload. [Claude Opus 5.5, 2026-12-04]
    internal static class RumbleLog
    {
        private const Int64 MaxBytes = 512 * 1024;
        private const Int32 MaxQueued = 2000;
        private const Int32 IdleExitMs = 2000;

        private static readonly Object Gate = new Object();       // guards Pending, s_dropped, s_writer
        private static readonly Object WriteGate = new Object();  // one file writer at a time; taken before Gate
        private static readonly Queue<String> Pending = new Queue<String>();
        private static Int32 s_dropped;
        private static Thread s_writer;

        private static String FilePath => Path.Combine(RumbleSettings.FolderPath, "rumble.log");

        public static void Info(String message)
        {
            Write("INFO ", message);
        }

        public static void Error(String message, Exception ex = null)
        {
            Write("ERROR", ex == null ? message : message + ": " + ex);
        }

        // Writes every queued line now, on the calling thread. Used by Plugin.Unload so the last lines are not lost.
        public static void Flush()
        {
            WriteQueued();
        }

        private static void Write(String level, String message)
        {
            try
            {
                var line = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") + " " + level + " " + message + Environment.NewLine;

                lock (Gate)
                {
                    // Bounded, so a flood (a misbehaving game with VerboseLog on) cannot grow memory without limit.
                    if (Pending.Count >= MaxQueued)
                    {
                        s_dropped++;
                        return;
                    }

                    Pending.Enqueue(line);

                    if (s_writer == null)
                    {
                        s_writer = new Thread(WriterLoop) { IsBackground = true, Name = "GameRumble log writer" };
                        s_writer.Start();
                    }
                    else
                    {
                        Monitor.Pulse(Gate);
                    }
                }
            }
            catch (Exception)
            {
                // Logging must never break the plugin.
            }
        }

        private static void WriterLoop()
        {
            while (true)
            {
                lock (Gate)
                {
                    while (Pending.Count == 0)
                    {
                        // Gone quiet: end the thread. s_writer is cleared under Gate, so the next Write starts a new one.
                        if (!Monitor.Wait(Gate, IdleExitMs) && Pending.Count == 0)
                        {
                            s_writer = null;
                            return;
                        }
                    }
                }

                WriteQueued();
            }
        }

        // Takes everything queued and appends it in one write, rotating the file first when it is too big.
        private static void WriteQueued()
        {
            try
            {
                lock (WriteGate)
                {
                    var text = new StringBuilder();
                    Int32 dropped;

                    lock (Gate)
                    {
                        if (Pending.Count == 0 && s_dropped == 0)
                        {
                            return;
                        }

                        while (Pending.Count > 0)
                        {
                            text.Append(Pending.Dequeue());
                        }

                        dropped = s_dropped;
                        s_dropped = 0;
                    }

                    if (dropped > 0)
                    {
                        text.Append(DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") + " ERROR " + dropped
                                    + " log lines were dropped because they came faster than they could be written" + Environment.NewLine);
                    }

                    Directory.CreateDirectory(RumbleSettings.FolderPath);

                    var info = new FileInfo(FilePath);
                    if (info.Exists && info.Length > MaxBytes)
                    {
                        var old = FilePath + ".old";
                        if (File.Exists(old))
                        {
                            File.Delete(old);
                        }

                        File.Move(FilePath, old);
                    }

                    File.AppendAllText(FilePath, text.ToString());
                }
            }
            catch (Exception)
            {
                // Logging must never break the plugin.
            }
        }
    }
}
