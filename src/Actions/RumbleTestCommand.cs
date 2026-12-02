// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;
    using System.Threading.Tasks;

    // Bind this to a mouse button or the Actions Ring: it plays a weak, a medium and a strong pulse.
    // If you feel all three, the haptic side works and any remaining problem is on the game / virtual-pad side.
    public class RumbleTestCommand : PluginDynamicCommand
    {
        public RumbleTestCommand()
            : base("Rumble test", "Plays a weak, a medium and a strong rumble pulse", "Game rumble")
        {
        }

        protected override void RunCommand(String actionParameter)
        {
            var events = this.Plugin.PluginEvents;

            Task.Run(async () =>
            {
                foreach (var name in new[] { RumbleEvents.Weak, RumbleEvents.Medium, RumbleEvents.Strong })
                {
                    events.RaiseEvent(name);
                    await Task.Delay(450);
                }
            });
        }
    }
}
