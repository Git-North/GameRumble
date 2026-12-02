// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;

    // Switches the virtual Xbox 360 controller on or off. While it is off, games see no extra controller,
    // so use this if you only want the controller around while gaming (or set "AutoStart": false in settings.json).
    // The mouse gives a short confirmation pulse: happy_alert = switched on, damp_state_change = switched off.
    public class RumblePadToggleCommand : PluginDynamicCommand
    {
        public RumblePadToggleCommand()
            : base("Game rumble on/off", "Switches the virtual Xbox 360 controller that receives game rumble on or off", "Game rumble")
        {
        }

        protected override void RunCommand(String actionParameter)
        {
            var plugin = this.Plugin as GameRumblePlugin;
            if (plugin != null)
            {
                plugin.ToggleBridge();
            }
        }
    }
}
