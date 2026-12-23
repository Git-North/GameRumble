// SPDX-License-Identifier: GPL-3.0-or-later
// Runs ViiperPad against a stand-in TCP server that answers the way VIIPER v0.9.0's source does (one request ending in a
// zero byte per connection, a JSON line, close; then a device stream with 2-byte rumble packets). Why: the server
// backend had never run at all; this cannot check the real server or the driver. [Claude Sonnet 5.6, 2026-12-23]
namespace Loupedeck.GameRumblePlugin
{
    using System;
    using System.Collections.Generic;
    using System.IO;
    using System.Linq;
    using System.Net;
    using System.Net.Sockets;
    using System.Text;
    using System.Threading;

    // The stand-in server. Restartable on the same port, so a test can make VIIPER disappear and come back.
    internal sealed class FakeViiper : IDisposable
    {
        private readonly Object _gate = new Object();
        private readonly List<TcpClient> _open = new List<TcpClient>();
        private TcpListener _listener;
        private NetworkStream _stream;

        public Int32 Port { get; private set; }
        public readonly List<String> Requests = new List<String>();
        public readonly ManualResetEventSlim StreamOpen = new ManualResetEventSlim(false);
        public String Buses = "[]";
        public String AddError;
        public Int32 InputBytes;

        // Listens on a free port the first time and on the same port afterwards. [Claude Sonnet 5.6, 2026-12-23]
        public void Start()
        {
            var listener = new TcpListener(IPAddress.Loopback, this.Port);
            listener.Server.SetSocketOption(SocketOptionLevel.Socket, SocketOptionName.ReuseAddress, true);
            listener.Start();
            this.Port = ((IPEndPoint)listener.LocalEndpoint).Port;
            this._listener = listener;
            new Thread(() => this.Accept(listener)) { IsBackground = true }.Start();
        }

        // Closes the listener and every connection, like a killed server process. [Claude Sonnet 5.6, 2026-12-23]
        public void Kill()
        {
            this._listener.Stop();
            lock (this._gate)
            {
                foreach (var c in this._open) c.Close();
                this._open.Clear();
                this._stream = null;
                this.StreamOpen.Reset();
            }
        }

        public void Send(params Byte[] bytes)
        {
            lock (this._gate)
            {
                this._stream.Write(bytes, 0, bytes.Length);
            }
        }

        public Int32 Count(String request)
        {
            lock (this._gate) return this.Requests.Count(r => r == request);
        }

        public void Dispose() => this.Kill();

        private void Accept(TcpListener listener)
        {
            try
            {
                while (true)
                {
                    var client = listener.AcceptTcpClient();
                    lock (this._gate) this._open.Add(client);
                    new Thread(() => this.Serve(client)) { IsBackground = true }.Start();
                }
            }
            catch (Exception)
            {
                // The listener was stopped.
            }
        }

        // One connection, routed like internal/server/api/server.go and its handlers. [Claude Sonnet 5.6, 2026-12-23]
        private void Serve(TcpClient client)
        {
            try
            {
                var stream = client.GetStream();
                var text = new MemoryStream();
                Int32 b;
                while ((b = stream.ReadByte()) > 0) text.WriteByte((Byte)b);
                if (b < 0) return;

                var request = Encoding.UTF8.GetString(text.ToArray());
                lock (this._gate) this.Requests.Add(request);
                var path = request.Split(' ')[0];
                var parts = path.Split('/');
                String reply = null;

                if (path == "ping") reply = "{\"server\":\"VIIPER\",\"version\":\"v0.9.0\"}";
                else if (path == "bus/list") reply = "{\"buses\":" + this.Buses + "}";
                else if (path == "bus/create") reply = "{\"busId\":1}";
                else if (parts.Length == 3 && parts[2] == "add") reply = this.AddError ?? "{\"busId\":1,\"devId\":\"1\",\"vid\":\"0x045e\",\"pid\":\"0x028e\",\"type\":\"xbox360\",\"deviceSpecific\":{}}";
                else if (parts.Length == 3 && parts[2] == "remove") reply = "{\"busId\":1,\"devId\":\"1\"}";

                if (reply != null)
                {
                    var bytes = Encoding.UTF8.GetBytes(reply + "\n");
                    stream.Write(bytes, 0, bytes.Length);
                    client.Close();
                    return;
                }

                lock (this._gate) this._stream = stream;
                this.StreamOpen.Set();
                var input = new Byte[64];
                Int32 n;
                while ((n = stream.Read(input, 0, input.Length)) > 0) Interlocked.Add(ref this.InputBytes, n);
            }
            catch (Exception)
            {
                // The client or Kill closed the connection.
            }
        }
    }

    internal static class ViiperPadTests
    {
        private static Boolean Wait(Func<Boolean> done, Int32 ms = 6000)
        {
            var until = Environment.TickCount64 + ms;
            while (!done() && Environment.TickCount64 < until) Thread.Sleep(10);
            return done();
        }

        // Fails if the plugin's requests, the rumble parsing, the reconnect or the silencing stop matching the protocol.
        // [Claude Sonnet 5.6, 2026-12-23]
        public static void Run(Action<Boolean, String> check)
        {
            using var server = new FakeViiper();
            server.Start();
            var settings = new RumbleSettings { ViiperPort = server.Port, ReconnectSeconds = 1 };
            var got = new List<String>();
            String[] Got()
            {
                lock (got) return got.ToArray();
            }

            var pad = new ViiperPad(settings);
            pad.Rumble += (l, r) => { lock (got) got.Add(l + "," + r); };
            pad.Start();

            check(server.StreamOpen.Wait(6000) && Wait(() => Volatile.Read(ref server.InputBytes) == 20),
                "VIIPER stand-in: stream opened and one 20-byte neutral state sent");
            check(server.Requests.SequenceEqual(new[] { "ping", "bus/list", "bus/create", "bus/1/add {\"type\":\"xbox360\"}", "bus/1/1" }),
                "requests in order: " + String.Join(" | ", server.Requests));

            server.Send(200);
            Thread.Sleep(200);
            var early = Got().Length;
            server.Send(17);
            check(early == 0 && Wait(() => Got().Length == 1) && Got()[0] == "200,17", "a packet split in two arrives once, whole");
            server.Send(0, 255, 1, 2, 0);
            Thread.Sleep(100);
            server.Send(0);
            check(Wait(() => Got().Length == 4) && String.Join(" ", Got()) == "200,17 0,255 1,2 0,0",
                "packets glued together are separated: " + String.Join(" ", Got()));

            lock (got) got.Clear();
            server.Send(150, 150);
            Wait(() => Got().Length == 1);
            server.Buses = "[1]";
            server.Kill();
            check(Wait(() => Got().Length == 2) && Got()[1] == "0,0", "server gone mid-rumble: the pad reports silence");
            Thread.Sleep(1500);
            server.Start();
            check(server.StreamOpen.Wait(8000) && server.Count("bus/create") == 1 && server.Count("bus/1/1") == 2,
                "server back: reconnected and reused its bus");
            server.Send(9, 9);
            check(Wait(() => Got().Contains("9,9")), "rumble arrives after the reconnect");

            var removed = server.Count("bus/1/remove 1");
            pad.Stop();
            check(server.Count("bus/1/remove 1") == removed + 1 && !pad.IsRunning, "Stop removes the virtual controller");

            server.AddError = "{\"status\":409,\"title\":\"Conflict\",\"detail\":\"Failed to auto-attach device: no driver\"}";
            var opened = server.Count("bus/1/1");
            var adds = server.Count("bus/1/add {\"type\":\"xbox360\"}");
            pad.Start();
            check(Wait(() => server.Count("bus/1/add {\"type\":\"xbox360\"}") >= adds + 2) && server.Count("bus/1/1") == opened,
                "an error reply is retried and no stream is opened");
            pad.Dispose();
            RumbleLog.Flush();
            check(File.ReadAllText(Path.Combine(RumbleSettings.FolderPath, "rumble.log")).Contains("Failed to auto-attach device"),
                "the server's error text reaches rumble.log");
        }
    }
}
