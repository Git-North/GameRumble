// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;

    // Stops the mouse pulsing right away and keeps the virtual controller on; the next vibration from the game starts
    // the pulses again. Meant for a button within easy reach, such as the big thumb button on MX Master mice.
    // Why: a game that crashes or freezes while rumbling never sends "stop", so the pulses would go on until the pad is
    // switched off, and switching it off would also unplug the controller from a game that is still running.
    // [Claude Opus 5.5, 2026-12-09]
    public class StopRumbleCommand : PluginDynamicCommand
    {
        public StopRumbleCommand()
            : base("Stop rumble", "Stops the current rumble pulses; the game's next vibration starts them again", "Game rumble")
        {
        }

        protected override void RunCommand(String actionParameter)
        {
            var plugin = this.Plugin as GameRumblePlugin;
            if (plugin != null)
            {
                plugin.StopRumble();
            }
        }
    }
}
