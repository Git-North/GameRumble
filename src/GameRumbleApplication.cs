// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;

    // The Logi Actions SDK requires an Application class next to the Plugin class. This plugin is universal
    // (GameRumblePlugin.HasNoApplication is true), so it is not tied to any application and this is a stub.
    public class GameRumbleApplication : ClientApplication
    {
        public GameRumbleApplication()
        {
        }

        // Would link the plugin to a Windows application by process name.
        protected override String GetProcessName() => "";

        // Would link the plugin to a macOS application by bundle name.
        protected override String GetBundleName() => "";

        public override ClientApplicationStatus GetApplicationStatus() => ClientApplicationStatus.Unknown;
    }
}
