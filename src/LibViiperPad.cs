// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;
    using System.Threading;

    // Runs VIIPER's USB/IP stack inside this process through libVIIPER (see LibViiperNative) and keeps one
    // virtual Xbox 360 controller plugged in. Rumble from games arrives through a native callback.
    //
    // Still required on the machine: the usbip-win2 driver, which libVIIPER uses to attach the device to Windows.
    // No separate VIIPER server process is needed.
    //
    // libVIIPER rules followed here: all calls are made from our own worker thread, never from inside a callback;
    // callbacks only forward the two motor values; delegates given to native code are static, so they cannot be
    // garbage collected while native code might still call them.
    internal sealed class LibViiperPad : IPadBackend
    {
        private static readonly VIIPERLogCallbackDelegate LogCallback = OnNativeLog;
        private static readonly Xbox360RumbleCallbackDelegate RumbleCallback = OnNativeRumble;
        private static volatile Session s_active;   // the session whose rumble callbacks are forwarded
        private static volatile Boolean s_verbose;

        private readonly RumbleSettings _settings;
        private readonly Object _gate = new Object();
        private Session _session;
        private String _lastNote;

        public LibViiperPad(RumbleSettings settings)
        {
            this._settings = settings;
        }

        // Raised on a libVIIPER thread. left = large (low frequency) motor, right = small (high frequency) motor.
        public event Action<Byte, Byte> Rumble;

        public Boolean IsRunning
        {
            get
            {
                lock (this._gate)
                {
                    return this._session != null;
                }
            }
        }

        public void Start()
        {
            lock (this._gate)
            {
                if (this._session != null)
                {
                    return;
                }

                var session = new Session { Pad = this };
                session.Thread = new Thread(() => this.Run(session)) { IsBackground = true, Name = "GameRumble libVIIPER pad" };
                this._session = session;
                this._lastNote = null; // log the next "ready" / problem line again
                session.Thread.Start();
            }
        }

        // Stops the worker, which removes the device and closes the server before it exits.
        public void Stop()
        {
            Session session;

            lock (this._gate)
            {
                session = this._session;
                this._session = null;

                if (session == null)
                {
                    return;
                }

                session.Stopping = true;
                session.StopSignal.Set();
            }

            if (session.Thread != Thread.CurrentThread)
            {
                session.Thread.Join(5000);
            }
        }

        public void Dispose()
        {
            this.Stop();
        }

        private sealed class Session
        {
            public readonly ManualResetEventSlim StopSignal = new ManualResetEventSlim(false);
            public volatile Boolean Stopping;
            public Thread Thread;
            public LibViiperPad Pad;
        }

        private static void OnNativeLog(Int32 level, String message)
        {
            try
            {
                // Warnings and errors always, debug and info chatter only in verbose mode.
                if (level >= 4 || s_verbose)
                {
                    RumbleLog.Info("libVIIPER[" + level + "]: " + message);
                }
            }
            catch (Exception)
            {
                // Never let an exception travel back into native code.
            }
        }

        private static void OnNativeRumble(UIntPtr handle, Byte leftMotor, Byte rightMotor)
        {
            var active = s_active;
            if (active != null && !active.Stopping)
            {
                active.Pad.RaiseRumble(leftMotor, rightMotor);
            }
        }

        private void RaiseRumble(Byte left, Byte right)
        {
            try
            {
                this.Rumble?.Invoke(left, right);
            }
            catch (Exception ex)
            {
                RumbleLog.Error("Rumble handler failed", ex);
            }
        }

        private void Run(Session session)
        {
            var failures = 0;

            while (!session.Stopping)
            {
                try
                {
                    this.RunOnce(session);
                    failures = 0;
                }
                catch (Exception ex)
                {
                    if (session.Stopping)
                    {
                        break;
                    }

                    failures++;
                    this.Note("libVIIPER problem: " + ex.Message + " (will retry)");
                }

                if (session.Stopping)
                {
                    break;
                }

                // Back off while a problem persists (missing driver, port in use ...), but never wait longer than 30 s.
                var seconds = Math.Min(30, this._settings.ReconnectSeconds * (failures + 1));
                if (session.StopSignal.Wait(seconds * 1000))
                {
                    break;
                }
            }
        }

        // Creates server, bus and device, then keeps them alive until the session is stopped.
        private void RunOnce(Session session)
        {
            LibViiperNative.Initialise(this._settings.LibraryPath);

            s_verbose = this._settings.VerboseLog;

            var address = this._settings.UsbIpAddress;
            if (!IsLoopback(address))
            {
                this.Note("Warning: " + address + " is not a loopback address, so other machines could reach this USB/IP server");
            }

            var config = new USBServerConfig { addr = address };
            var server = UIntPtr.Zero;
            var device = UIntPtr.Zero;
            UInt32 bus = 0;
            var busCreated = false;

            try
            {
                if (!LibViiperNative.NewUSBServer(ref config, out server, LogCallback))
                {
                    throw new InvalidOperationException("NewUSBServer failed. Is " + address + " already in use?");
                }

                if (!LibViiperNative.CreateUSBBus(server, ref bus))
                {
                    throw new InvalidOperationException("CreateUSBBus failed");
                }

                busCreated = true;

                if (!LibViiperNative.CreateXbox360Device(server, out device, bus, true, 0, 0, 0))
                {
                    throw new InvalidOperationException(
                        "CreateXbox360Device failed. Is usbip-win2 installed, and is this user allowed to attach USB/IP devices? Try \"Backend\": \"server\".");
                }

                s_active = session;

                if (!LibViiperNative.SetXbox360RumbleCallback(device, RumbleCallback))
                {
                    throw new InvalidOperationException("SetXbox360RumbleCallback failed");
                }

                this.Note("Virtual Xbox 360 controller ready (embedded libVIIPER, USB/IP on " + address + "), waiting for game rumble");

                session.StopSignal.Wait();
            }
            finally
            {
                if (s_active == session)
                {
                    s_active = null;
                }

                // Tear down in reverse order, from this thread (never from a libVIIPER callback).
                if (device != UIntPtr.Zero)
                {
                    try
                    {
                        LibViiperNative.SetXbox360RumbleCallback(device, null);
                        LibViiperNative.RemoveXbox360Device(device);
                    }
                    catch (Exception ex)
                    {
                        RumbleLog.Error("Removing the virtual controller failed", ex);
                    }
                }

                if (busCreated)
                {
                    try
                    {
                        LibViiperNative.RemoveUSBBus(server, bus);
                    }
                    catch (Exception ex)
                    {
                        RumbleLog.Error("Removing the USB bus failed", ex);
                    }
                }

                if (server != UIntPtr.Zero)
                {
                    try
                    {
                        LibViiperNative.CloseUSBServer(server);
                    }
                    catch (Exception ex)
                    {
                        RumbleLog.Error("Closing the USB/IP server failed", ex);
                    }
                }
            }
        }

        private static Boolean IsLoopback(String address)
        {
            return address.StartsWith("localhost", StringComparison.OrdinalIgnoreCase)
                || address.StartsWith("127.", StringComparison.Ordinal)
                || address.StartsWith("[::1]", StringComparison.Ordinal);
        }

        // Logs a message unless it repeats the previous one, so a retry loop does not flood the log.
        private void Note(String message)
        {
            if (message == this._lastNote)
            {
                return;
            }

            this._lastNote = message;
            RumbleLog.Info(message);
        }
    }
}
