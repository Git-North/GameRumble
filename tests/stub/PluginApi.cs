// SPDX-License-Identifier: GPL-3.0-or-later
// Stand-in for the proprietary Logi PluginApi.dll, with only the members GameRumble uses.
// Why: lets the plugin's own C# be compiled on a Mac without installing Logitech software; it cannot check that the
// real SDK has these members or signatures. [Claude Opus 5.5, 2026-12-04]
namespace Loupedeck
{
    using System;

    public enum ClientApplicationStatus { Unknown }

    public abstract class ClientApplication
    {
        protected virtual String GetProcessName() => "";
        protected virtual String GetBundleName() => "";
        public virtual ClientApplicationStatus GetApplicationStatus() => ClientApplicationStatus.Unknown;
    }

    public sealed class PluginEvents
    {
        public void AddEvent(String name, String displayName, String description) { }
        public void RaiseEvent(String name) { }
    }

    public abstract class Plugin
    {
        public PluginEvents PluginEvents { get; } = new PluginEvents();
        public virtual Boolean UsesApplicationApiOnly => false;
        public virtual Boolean HasNoApplication => false;
        public abstract void Load();
        public abstract void Unload();
    }

    public abstract class PluginDynamicCommand
    {
        protected PluginDynamicCommand(String displayName, String description, String groupName) { }
        public Plugin Plugin { get; }
        protected virtual void RunCommand(String actionParameter) { }
    }
}
