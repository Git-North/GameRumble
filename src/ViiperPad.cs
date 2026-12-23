// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;
    using System.Globalization;
    using System.IO;
    using System.Net.Sockets;
    using System.Text;
    using System.Text.Json;
    using System.Threading;

    // A minimal client for VIIPER's documented TCP API (docs/api/overview.md and docs/devices/xbox360.md in
    // github.com/Alia5/VIIPER). It keeps one virtual Xbox 360 controller plugged into a local VIIPER server and
    // reports the rumble that games send to it.
    //
    // Plain BCL only: no NuGet packages, no native DLLs, and no driver of our own. VIIPER (a separate process) and
    // the usbip-win2 driver it builds on do the actual device emulation.
    //
    // The protocol, as documented:
    //   management call : "<path>[ <payload>]\0" on a fresh TCP connection (default 127.0.0.1:3242); the server
    //                     answers with one JSON line and then closes the connection
    //                       ping | bus/list | bus/create | bus/<busId>/add {"type":"xbox360"} | bus/<busId>/remove <devId>
    //   device stream   : a new TCP connection that sends "bus/<busId>/<devId>\0" (no reply is sent), then raw binary:
    //                       we send 20-byte input states; the server sends 2-byte rumble packets (left, right, 0-255)
    //   a device that does not get its stream within about 5 s of "add" is removed again by the server.
    internal sealed class ViiperPad : IPadBackend
    {
        private const Int32 InputStateSize = 20;
        private const Int32 RumbleSize = 2;
        private const Int32 StopJoinMs = 3000;

        private readonly RumbleSettings _settings;
        private readonly Object _gate = new Object();
        private Session _session;
        private String _lastNote;

        public ViiperPad(RumbleSettings settings)
        {
            this._settings = settings;
        }

        // Raised on the worker thread. left = large (low frequency) motor, right = small (high frequency) motor.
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

        // Starts the background worker that connects to VIIPER (and reconnects whenever the link drops).
        public void Start()
        {
            lock (this._gate)
            {
                if (this._session != null)
                {
                    return;
                }

                var session = new Session();
                session.Thread = new Thread(() => this.Run(session)) { IsBackground = true, Name = "GameRumble VIIPER pad" };
                this._session = session;
                this._lastNote = null; // log the next "connected" / problem line again
                session.Thread.Start();
            }
        }

        // Stops the worker, which removes the virtual controller from the VIIPER server before it exits.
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
                CloseQuietly(session.Stream); // wakes the reader if it is blocked in Read
            }

            if (session.Thread != Thread.CurrentThread)
            {
                session.Thread.Join(StopJoinMs);
            }
        }

        public void Dispose()
        {
            this.Stop();
        }

        // One background worker and everything it owns, so a stopped worker can never touch a newer one's state.
        private sealed class Session
        {
            public readonly ManualResetEventSlim StopSignal = new ManualResetEventSlim(false);
            public volatile Boolean Stopping;
            public Thread Thread;
            public TcpClient Stream; // guarded by ViiperPad._gate
        }

        private void Run(Session session)
        {
            while (!session.Stopping)
            {
                try
                {
                    this.RunOnce(session);

                    if (!session.Stopping)
                    {
                        this.Note("The VIIPER device stream ended; reconnecting");
                    }
                }
                catch (Exception ex)
                {
                    if (!session.Stopping)
                    {
                        this.ReportProblem(ex);
                    }
                }

                // Wait before reconnecting, but wake up immediately when asked to stop.
                if (session.StopSignal.Wait(this._settings.ReconnectSeconds * 1000))
                {
                    break;
                }
            }
        }

        // One connection attempt: add a virtual controller, then read its rumble until the stream ends.
        private void RunOnce(Session session)
        {
            var hello = this.Call("ping");
            this.Note("Connected to VIIPER " + ReadString(hello, "version", false));

            var busId = this.EnsureBus();
            var added = this.Call("bus/" + busId + "/add", "{\"type\":\"xbox360\"}");
            var devId = ReadString(added, "devId");

            try
            {
                using (var client = this.Connect(false))
                {
                    var stream = client.GetStream();

                    lock (this._gate)
                    {
                        if (session.Stopping)
                        {
                            return;
                        }

                        session.Stream = client;
                    }

                    var handshake = Encoding.UTF8.GetBytes("bus/" + busId + "/" + devId + "\0");
                    stream.Write(handshake, 0, handshake.Length);

                    // Start from a neutral controller state, the way a feeder application would.
                    stream.Write(new Byte[InputStateSize], 0, InputStateSize);

                    this.Note("Virtual Xbox 360 controller ready (VIIPER bus " + busId + ", device " + devId + "), waiting for game rumble");

                    var packet = new Byte[RumbleSize];
                    var rumbling = false;

                    try
                    {
                        while (!session.Stopping && ReadExactly(stream, packet))
                        {
                            rumbling = packet[0] != 0 || packet[1] != 0;
                            this.RaiseRumble(packet[0], packet[1]);
                        }
                    }
                    finally
                    {
                        // Reports silence when the stream ends mid-rumble. Why: nothing else will ever send "stop" after a
                        // server that died, and the mouse would pulse until it came back. [Claude Sonnet 5.6, 2026-12-23]
                        if (rumbling && !session.Stopping)
                        {
                            this.RaiseRumble(0, 0);
                        }
                    }
                }
            }
            finally
            {
                lock (this._gate)
                {
                    session.Stream = null;
                }

                this.RemoveDevice(busId, devId);
            }
        }

        // Reuses an existing bus (VIIPER may be shared with other apps) or creates one.
        private Int32 EnsureBus()
        {
            var list = this.Call("bus/list");

            using (var doc = JsonDocument.Parse(list))
            {
                ThrowIfProblem(doc.RootElement, list);

                JsonElement buses;
                if (doc.RootElement.TryGetProperty("buses", out buses)
                    && buses.ValueKind == JsonValueKind.Array
                    && buses.GetArrayLength() > 0)
                {
                    return buses[0].GetInt32();
                }
            }

            return Int32.Parse(ReadString(this.Call("bus/create"), "busId"), CultureInfo.InvariantCulture);
        }

        private void RemoveDevice(Int32 busId, String devId)
        {
            try
            {
                this.Call("bus/" + busId + "/remove", devId);
            }
            catch (Exception)
            {
                // The server may already be gone, and it drops orphaned devices by itself after a few seconds.
            }
        }

        // One management request on its own connection; the server ends its reply by closing the connection.
        private String Call(String path, String payload = null)
        {
            using (var client = this.Connect(true))
            {
                var stream = client.GetStream();
                var request = payload == null ? path : path + " " + payload;
                var bytes = Encoding.UTF8.GetBytes(request + "\0");
                stream.Write(bytes, 0, bytes.Length);

                using (var reply = new MemoryStream())
                {
                    stream.CopyTo(reply);
                    return Encoding.UTF8.GetString(reply.ToArray()).Trim();
                }
            }
        }

        // The device stream must not have a read timeout (it is silent until a game rumbles); management calls do.
        private TcpClient Connect(Boolean management)
        {
            var client = new TcpClient();

            try
            {
                client.NoDelay = true;

                if (management)
                {
                    client.ReceiveTimeout = 5000;
                    client.SendTimeout = 5000;
                }

                var connecting = client.ConnectAsync(this._settings.ViiperHost, this._settings.ViiperPort);

                try
                {
                    if (!connecting.Wait(3000))
                    {
                        throw new TimeoutException("No answer from " + this._settings.ViiperHost + ":" + this._settings.ViiperPort);
                    }
                }
                catch (AggregateException ex)
                {
                    throw ex.InnerException ?? ex;
                }

                return client;
            }
            catch (Exception)
            {
                client.Dispose();
                throw;
            }
        }

        private static Boolean ReadExactly(Stream stream, Byte[] buffer)
        {
            var read = 0;

            while (read < buffer.Length)
            {
                var count = stream.Read(buffer, read, buffer.Length - read);
                if (count <= 0)
                {
                    return false; // the server closed the stream
                }

                read += count;
            }

            return true;
        }

        private static String ReadString(String json, String name, Boolean required = true)
        {
            using (var doc = JsonDocument.Parse(json))
            {
                ThrowIfProblem(doc.RootElement, json);

                JsonElement value;
                if (doc.RootElement.TryGetProperty(name, out value))
                {
                    return value.ValueKind == JsonValueKind.String ? value.GetString() : value.ToString();
                }
            }

            if (required)
            {
                throw new InvalidOperationException("The VIIPER reply has no '" + name + "' field: " + json);
            }

            return "(unknown version)";
        }

        // VIIPER reports errors as RFC 7807 style JSON with an HTTP-like "status" field.
        private static void ThrowIfProblem(JsonElement root, String json)
        {
            JsonElement status;
            if (root.ValueKind == JsonValueKind.Object
                && root.TryGetProperty("status", out status)
                && status.ValueKind == JsonValueKind.Number
                && status.GetInt32() >= 400)
            {
                throw new InvalidOperationException("VIIPER answered with an error: " + json);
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

        private void ReportProblem(Exception ex)
        {
            var socket = ex as SocketException ?? ex.InnerException as SocketException;
            var retry = " (retrying every " + this._settings.ReconnectSeconds + " s)";

            if (socket != null && socket.SocketErrorCode == SocketError.ConnectionRefused)
            {
                this.Note("VIIPER server not reachable at " + this._settings.ViiperHost + ":" + this._settings.ViiperPort
                          + ". Start it (viiper server) and the virtual controller will appear" + retry);
            }
            else
            {
                this.Note("VIIPER problem: " + ex.Message + retry);
            }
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

        private static void CloseQuietly(TcpClient client)
        {
            try
            {
                client?.Close();
            }
            catch (Exception)
            {
            }
        }
    }
}
