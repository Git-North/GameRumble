// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;
    using System.Threading.Tasks;

    // Forwards the rumble that games send to a virtual Xbox 360 controller (provided by VIIPER, embedded or as a server)
    // to the MX Master 4 haptic motor, by raising Logi Actions SDK haptic events.
    public class GameRumblePlugin : Plugin
    {
        private RumbleBridge _bridge;

        // Universal plugin: not tied to one application.
        public override Boolean UsesApplicationApiOnly => true;

        public override Boolean HasNoApplication => true;

        public override void Load()
        {
            RumbleLog.Info("Plugin loading");

            // Event names must match events/DefaultEventSource.yaml and
            // events/extra/eventMapping.yaml exactly (case sensitive).
            this.PluginEvents.AddEvent(RumbleEvents.Weak, "Weak rumble pulse", "Played while a game asks for weak vibration");
            this.PluginEvents.AddEvent(RumbleEvents.Medium, "Medium rumble pulse", "Played while a game asks for medium vibration");
            this.PluginEvents.AddEvent(RumbleEvents.Strong, "Strong rumble pulse", "Played while a game asks for strong vibration");
            this.PluginEvents.AddEvent(RumbleEvents.PadOn, "Rumble pad on", "Confirmation when the virtual pad is switched on");
            this.PluginEvents.AddEvent(RumbleEvents.PadOff, "Rumble pad off", "Confirmation when the virtual pad is switched off");

            var settings = RumbleSettings.Load();
            RumbleLog.Info("Backend: " + settings.Backend);
            var bridge = new RumbleBridge(settings, name => this.PluginEvents.RaiseEvent(name));
            this._bridge = bridge;

            if (settings.AutoStart)
            {
                // Returns immediately: the connection to VIIPER is made (and retried) on a background thread.
                bridge.Start();
            }
        }

        public override void Unload()
        {
            var bridge = this._bridge;
            this._bridge = null;
            bridge?.Dispose();

            RumbleLog.Info("Plugin unloaded");

            // The log is written by a background thread; write the last lines before the plugin goes away. [Claude Opus 5.5, 2026-12-04]
            RumbleLog.Flush();
        }

        // Called by StopRumbleCommand. Runs on the caller's thread: it only takes the pulse lock briefly, no I/O.
        // No confirmation pulse, since the motor going quiet is the confirmation. [Claude Opus 5.5, 2026-12-09]
        internal void StopRumble()
        {
            this._bridge?.StopPulses();
        }

        // Called by RumblePadToggleCommand.
        internal void ToggleBridge()
        {
            var bridge = this._bridge;
            if (bridge == null)
            {
                return;
            }

            Task.Run(() =>
            {
                try
                {
                    var on = bridge.Toggle();
                    this.PluginEvents.RaiseEvent(on ? RumbleEvents.PadOn : RumbleEvents.PadOff);
                }
                catch (Exception ex)
                {
                    RumbleLog.Error("Toggle failed", ex);
                }
            });
        }
    }
}
