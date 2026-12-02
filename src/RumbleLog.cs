// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;
    using System.IO;

    // Minimal file logger: %LOCALAPPDATA%\GameRumbleHaptics\rumble.log (rotated at 512 KB).
    // Independent of the SDK so it keeps working while the plugin is failing to start.
    internal static class RumbleLog
    {
        private const Int64 MaxBytes = 512 * 1024;
        private static readonly Object Gate = new Object();

        private static String FilePath => Path.Combine(RumbleSettings.FolderPath, "rumble.log");

        public static void Info(String message)
        {
            Write("INFO ", message);
        }

        public static void Error(String message, Exception ex = null)
        {
            Write("ERROR", ex == null ? message : message + ": " + ex);
        }

        private static void Write(String level, String message)
        {
            try
            {
                lock (Gate)
                {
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

                    var line = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") + " " + level + " " + message + Environment.NewLine;
                    File.AppendAllText(FilePath, line);
                }
            }
            catch (Exception)
            {
                // Logging must never break the plugin.
            }
        }
    }
}
