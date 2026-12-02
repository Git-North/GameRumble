// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;
    using System.Collections.Generic;
    using System.IO;
    using System.Linq;
    using System.Reflection;
    using System.Runtime.InteropServices;

    // P/Invoke declarations for libVIIPER, taken from the "C# Bindings" page of the VIIPER documentation
    // (https://github.com/Alia5/VIIPER). Only the server lifecycle and the Xbox 360 device are declared,
    // which is all this plugin needs. libVIIPER itself is GPL-3.0 licensed; see THIRD-PARTY-NOTICES.md.

    // level: -4 debug, 0 info, 4 warn, 8 error
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    internal delegate void VIIPERLogCallbackDelegate(Int32 level, [MarshalAs(UnmanagedType.LPStr)] String message);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    internal delegate void Xbox360RumbleCallbackDelegate(UIntPtr handle, Byte leftMotor, Byte rightMotor);

    // Zeroed fields select libVIIPER's defaults. Note that its default address is 0.0.0.0:3241 (all network
    // interfaces), so this plugin always sets "addr" explicitly.
    [StructLayout(LayoutKind.Sequential)]
    internal struct USBServerConfig
    {
        [MarshalAs(UnmanagedType.LPStr)]
        public String addr;
        public UInt64 connection_timeout_ms;
        public UInt64 device_handler_connect_timeout_ms;
        public UInt32 write_batch_flush_interval_ms;
    }

    internal static class LibViiperNative
    {
        private const String Lib = "libVIIPER";
        private const String DllName = "libVIIPER.dll";

        private static readonly String[] RequiredExports =
        {
            "NewUSBServer", "CloseUSBServer", "CreateUSBBus", "RemoveUSBBus",
            "CreateXbox360Device", "SetXbox360RumbleCallback", "RemoveXbox360Device",
        };

        private static readonly Object Gate = new Object();
        private static String s_path;

        // All functions return true on success.
        [DllImport(Lib, CallingConvention = CallingConvention.Cdecl)]
        [return: MarshalAs(UnmanagedType.I1)]
        internal static extern Boolean NewUSBServer([In] ref USBServerConfig config, out UIntPtr outHandle, VIIPERLogCallbackDelegate logCallback);

        [DllImport(Lib, CallingConvention = CallingConvention.Cdecl)]
        [return: MarshalAs(UnmanagedType.I1)]
        internal static extern Boolean CloseUSBServer(UIntPtr handle);

        [DllImport(Lib, CallingConvention = CallingConvention.Cdecl)]
        [return: MarshalAs(UnmanagedType.I1)]
        internal static extern Boolean CreateUSBBus(UIntPtr serverHandle, ref UInt32 busID);

        [DllImport(Lib, CallingConvention = CallingConvention.Cdecl)]
        [return: MarshalAs(UnmanagedType.I1)]
        internal static extern Boolean RemoveUSBBus(UIntPtr serverHandle, UInt32 busID);

        [DllImport(Lib, CallingConvention = CallingConvention.Cdecl)]
        [return: MarshalAs(UnmanagedType.I1)]
        internal static extern Boolean CreateXbox360Device(
            UIntPtr serverHandle,
            out UIntPtr outDeviceHandle,
            UInt32 busID,
            [MarshalAs(UnmanagedType.I1)] Boolean autoAttachLocalhost,
            UInt16 idVendor,
            UInt16 idProduct,
            Byte xinputSubType);

        // Pass null to clear the callback.
        [DllImport(Lib, CallingConvention = CallingConvention.Cdecl)]
        [return: MarshalAs(UnmanagedType.I1)]
        internal static extern Boolean SetXbox360RumbleCallback(UIntPtr deviceHandle, Xbox360RumbleCallbackDelegate callback);

        [DllImport(Lib, CallingConvention = CallingConvention.Cdecl)]
        [return: MarshalAs(UnmanagedType.I1)]
        internal static extern Boolean RemoveXbox360Device(UIntPtr deviceHandle);

        // Finds libVIIPER.dll, loads it, checks that it exports what we call, and makes the [DllImport("libVIIPER")]
        // declarations above resolve to that exact file. Throws with a readable message when anything is wrong.
        // The library is never unloaded: it embeds a Go runtime, which cannot be unloaded from a process.
        internal static void Initialise(String configuredPath)
        {
            lock (Gate)
            {
                if (s_path != null)
                {
                    return;
                }

                var searched = new List<String>();
                var path = FindLibrary(configuredPath, searched);
                if (path == null)
                {
                    throw new DllNotFoundException(
                        DllName + " not found. Run scripts\\Get-LibViiper.ps1 (a build does that automatically), or put the file in "
                        + RumbleSettings.FolderPath + ", or set LibraryPath in settings.json. Looked at: " + String.Join("; ", searched));
                }

                var handle = NativeLibrary.Load(path);
                var missing = new List<String>();
                foreach (var name in RequiredExports)
                {
                    IntPtr export;
                    if (!NativeLibrary.TryGetExport(handle, name, out export))
                    {
                        missing.Add(name);
                    }
                }

                if (missing.Count > 0)
                {
                    throw new EntryPointNotFoundException(
                        path + " does not export " + String.Join(", ", missing) + ". It is probably not a libVIIPER release this plugin supports.");
                }

                s_path = path;

                try
                {
                    NativeLibrary.SetDllImportResolver(typeof(LibViiperNative).Assembly, Resolve);
                }
                catch (InvalidOperationException)
                {
                    // A resolver is already registered for this assembly (a previous Initialise); it uses the same path.
                }

                RumbleLog.Info("Using libVIIPER at " + path);
            }
        }

        private static IntPtr Resolve(String libraryName, Assembly assembly, DllImportSearchPath? searchPath)
        {
            if (libraryName == Lib && s_path != null)
            {
                return NativeLibrary.Load(s_path);
            }

            return IntPtr.Zero; // anything else: default lookup
        }

        private static String FindLibrary(String configuredPath, List<String> searched)
        {
            // 1. An explicit path from settings.json.
            if (!String.IsNullOrWhiteSpace(configuredPath))
            {
                searched.Add(configuredPath);
                if (File.Exists(configuredPath))
                {
                    return Path.GetFullPath(configuredPath);
                }
            }

            // 2. Next to the plugin DLL (the build copies src\native\libVIIPER.dll there), below it, or in its parent folders.
            var folder = Path.GetDirectoryName(typeof(LibViiperNative).Assembly.Location);
            if (String.IsNullOrEmpty(folder))
            {
                folder = AppContext.BaseDirectory;
            }

            searched.Add(folder + " (and sub folders)");
            try
            {
                var found = Directory.EnumerateFiles(folder, DllName, SearchOption.AllDirectories).FirstOrDefault();
                if (found != null)
                {
                    return found;
                }
            }
            catch (Exception ex)
            {
                RumbleLog.Error("Searching " + folder + " for " + DllName + " failed", ex);
            }

            var parent = Directory.GetParent(folder);
            for (var i = 0; i < 2 && parent != null; i++, parent = parent.Parent)
            {
                var candidate = Path.Combine(parent.FullName, DllName);
                searched.Add(candidate);
                if (File.Exists(candidate))
                {
                    return candidate;
                }
            }

            // 3. A fixed per-user location that survives rebuilds.
            var perUser = Path.Combine(RumbleSettings.FolderPath, DllName);
            searched.Add(perUser);
            return File.Exists(perUser) ? perUser : null;
        }
    }
}
