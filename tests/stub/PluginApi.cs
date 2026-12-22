// SPDX-License-Identifier: GPL-3.0-or-later
// Stand-in for the proprietary Logi PluginApi.dll, with only the members GameRumble uses.
// Why: lets the plugin's own C# be compiled on a Mac without installing Logitech software; it cannot check that the
// real SDK has these members or signatures. Shapes follow the public API reference for Plugin API 6.4.2
// (logitech.github.io/actions-sdk-docs, read 2026-12-23). [Claude Sonnet 5.6, 2026-12-23]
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

    // Only the value the default argument below needs.
    public enum DeviceType { All }

    public abstract class Plugin : IDisposable
    {
        public PluginEvents PluginEvents { get; } = new PluginEvents();
        public virtual Boolean UsesApplicationApiOnly => false;
        public virtual Boolean HasNoApplication => false;
        public virtual void Load() { }
        public virtual void Unload() { }
        public void Dispose() { }
    }

    public abstract class PluginDynamicCommand
    {
        protected PluginDynamicCommand(String displayName, String description, String groupName, DeviceType supportedDevices = DeviceType.All) { }
        public Plugin Plugin { get; }
        protected virtual void RunCommand(String actionParameter) { }
    }
}
