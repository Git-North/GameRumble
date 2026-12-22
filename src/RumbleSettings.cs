// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;
    using System.IO;
    using System.Text.Json;

    // Tunables for the rumble -> haptics mapping. Stored as JSON so they can be edited without rebuilding:
    //   %LOCALAPPDATA%\GameRumbleHaptics\settings.json
    // The file is created with these defaults on first load. Restart the Logi Plugin Service after editing it.
    public sealed class RumbleSettings
    {
        public const String BackendLibViiper = "libviiper";
        public const String BackendServer = "server";

        // Switch the virtual controller on as soon as the plugin loads. Set to false and use the
        // "Game rumble on/off" action if you only want the controller present while gaming.
        public Boolean AutoStart { get; set; } = true;

        // Which way to get the virtual controller:
        //   "libviiper" (default): VIIPER's USB/IP stack runs inside the Logi Plugin Service through libVIIPER.dll.
        //   "server": talk to a separately running VIIPER server over TCP (needs no DLL, see ViiperHost/ViiperPort).
        public String Backend { get; set; } = BackendLibViiper;

        // libviiper backend: where its embedded USB/IP server listens. Keep it on localhost: libVIIPER's own
        // default would listen on every network interface. The port must differ from a standalone VIIPER's 3241.
        public String UsbIpAddress { get; set; } = "localhost:3245";

        // libviiper backend: optional full path to libVIIPER.dll. Empty = look next to the plugin, then in
        // %LOCALAPPDATA%\GameRumbleHaptics.
        public String LibraryPath { get; set; } = "";

        // server backend: where the VIIPER server's management API listens (its default is port 3242). Only a
        // local server without authentication is supported; VIIPER does not require a password for localhost by default.
        public String ViiperHost { get; set; } = "127.0.0.1";

        public Int32 ViiperPort { get; set; } = 3242;

        // How long to wait before trying to reach VIIPER again after the link drops or the server is not running.
        public Int32 ReconnectSeconds { get; set; } = 3;

        // Game strength (0-255, the larger of the two motors) below this is treated as "no rumble".
        public Int32 MinStrength { get; set; } = 1;

        // Strength up to WeakMax is "weak", up to MediumMax is "medium", above is "strong".
        public Int32 WeakMax { get; set; } = 85;

        public Int32 MediumMax { get; set; } = 170;

        // Time between pulses while rumble is held, per level.
        public Int32 WeakIntervalMs { get; set; } = 200;

        public Int32 MediumIntervalMs { get; set; } = 140;

        public Int32 StrongIntervalMs { get; set; } = 90;

        // Never start two pulses closer together than this, even when the game changes rumble rapidly.
        public Int32 MinGapMs { get; set; } = 60;

        // Log every vibration change a game sends (noisy; for troubleshooting).
        public Boolean VerboseLog { get; set; } = false;

        // Set only by the behaviour tests, to a temporary folder. Why set only from code: they must never touch a real user's
        // files, and no setting or environment variable should be able to move them. [Claude Sonnet 5.6, 2026-12-23]
        internal static String FolderOverride { get; set; }

        internal static String FolderPath =>
            FolderOverride
            ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "GameRumbleHaptics");

        internal static RumbleSettings Load()
        {
            var settings = new RumbleSettings();

            try
            {
                Directory.CreateDirectory(FolderPath);

                var file = Path.Combine(FolderPath, "settings.json");
                var options = new JsonSerializerOptions
                {
                    PropertyNameCaseInsensitive = true,
                    WriteIndented = true,
                    ReadCommentHandling = JsonCommentHandling.Skip,
                    AllowTrailingCommas = true,
                };

                if (File.Exists(file))
                {
                    settings = JsonSerializer.Deserialize<RumbleSettings>(File.ReadAllText(file), options) ?? settings;
                }
                else
                {
                    File.WriteAllText(file, JsonSerializer.Serialize(settings, options));
                }
            }
            catch (Exception ex)
            {
                RumbleLog.Error("Could not read settings.json, using defaults", ex);
                settings = new RumbleSettings();
            }

            settings.Sanitize();
            return settings;
        }

        private void Sanitize()
        {
            this.Backend = String.Equals((this.Backend ?? String.Empty).Trim(), BackendServer, StringComparison.OrdinalIgnoreCase)
                ? BackendServer
                : BackendLibViiper;

            if (String.IsNullOrWhiteSpace(this.UsbIpAddress))
            {
                this.UsbIpAddress = "localhost:3245";
            }

            this.UsbIpAddress = this.UsbIpAddress.Trim();
            this.LibraryPath = (this.LibraryPath ?? String.Empty).Trim();

            if (String.IsNullOrWhiteSpace(this.ViiperHost))
            {
                this.ViiperHost = "127.0.0.1";
            }

            this.ViiperPort = Clamp(this.ViiperPort, 1, 65535);
            this.ReconnectSeconds = Clamp(this.ReconnectSeconds, 1, 60);
            this.MinStrength = Clamp(this.MinStrength, 1, 254);
            this.WeakMax = Clamp(this.WeakMax, this.MinStrength, 254);
            this.MediumMax = Clamp(this.MediumMax, this.WeakMax, 255);
            // MinGapMs first, then no repeat interval below it. Why: MinGapMs is documented as the minimum time between
            // any two pulses, but the scheduler applies it only when rumble gets stronger; a held rumble repeats at its
            // interval, which could be shorter. [Claude Opus 5.5, 2026-12-04]
            this.MinGapMs = Clamp(this.MinGapMs, 20, 1000);
            var shortest = Math.Max(30, this.MinGapMs);
            this.WeakIntervalMs = Clamp(this.WeakIntervalMs, shortest, 2000);
            this.MediumIntervalMs = Clamp(this.MediumIntervalMs, shortest, 2000);
            this.StrongIntervalMs = Clamp(this.StrongIntervalMs, shortest, 2000);
        }

        private static Int32 Clamp(Int32 value, Int32 min, Int32 max)
        {
            return value < min ? min : (value > max ? max : value);
        }
    }
}
