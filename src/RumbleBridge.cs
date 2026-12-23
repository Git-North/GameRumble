// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;
    using System.Threading;

    // Names of the haptic events this plugin raises.
    // They must match package/events/DefaultEventSource.yaml and package/events/extra/eventMapping.yaml.
    internal static class RumbleEvents
    {
        public const String Weak = "rumbleWeak";
        public const String Medium = "rumbleMedium";
        public const String Strong = "rumbleStrong";
        public const String PadOn = "padOn";
        public const String PadOff = "padOff";
    }

    // Turns the rumble a game sends to the virtual controller (provided by VIIPER, embedded or as a server)
    // into a train of haptic pulses on the mouse.
    //
    // The MX Master 4 motor plays short fixed waveforms rather than a continuous hum, so a held rumble becomes
    // repeated pulses: three strength levels, each with its own waveform (see eventMapping.yaml) and spacing.
    internal sealed class RumbleBridge : IDisposable
    {
        private const Int32 LevelSilent = 0;
        private const Int32 LevelWeak = 1;
        private const Int32 LevelMedium = 2;
        private const Int32 LevelStrong = 3;

        private readonly RumbleSettings _settings;
        private readonly Action<String> _raise;
        private readonly IPadBackend _pad;
        private readonly Timer _timer;

        // Two locks, never nested the wrong way round: _lifecycle serialises Start/Stop/Dispose (which wait for the
        // VIIPER worker thread), _gate guards the pulse state. The worker's rumble callbacks only ever take _gate.
        private readonly Object _lifecycle = new Object();
        private readonly Object _gate = new Object();

        private Int32 _level;         // strength level last requested by the game
        private Int64 _lastPulseMs;   // Environment.TickCount64 of the last pulse
        private Boolean _seenRumble;
        private Boolean _disposed;

        public RumbleBridge(RumbleSettings settings, Action<String> raise)
        {
            this._settings = settings;
            this._raise = raise;
            this._timer = new Timer(this.OnTick, null, Timeout.Infinite, Timeout.Infinite);
            this._pad = settings.Backend == RumbleSettings.BackendServer
                ? (IPadBackend)new ViiperPad(settings)
                : new LibViiperPad(settings);
            this._pad.Rumble += this.OnFeedback;
        }

        public Boolean IsRunning => this._pad.IsRunning;

        // Switches the virtual controller on. Returns immediately; the connection to VIIPER is made in the background.
        public void Start()
        {
            lock (this._lifecycle)
            {
                if (!this._disposed)
                {
                    this._pad.Start();
                }
            }
        }

        // Switches the virtual controller off and silences the motor.
        public void Stop()
        {
            lock (this._lifecycle)
            {
                this._pad.Stop();
            }

            this.Silence();
            RumbleLog.Info("Virtual pad switched off");
        }

        // Returns true when the pad is switched on afterwards.
        // Check and switch happen under _lifecycle (re-entrant, so Start/Stop may take it again). Why: two quick presses
        // run on separate tasks and could both see "off", both start, and both confirm "on"; and after Dispose, Start
        // does nothing, so the answer is read back instead of assumed. [Claude Opus 5.5, 2026-12-04]
        public Boolean Toggle()
        {
            lock (this._lifecycle)
            {
                if (this.IsRunning)
                {
                    this.Stop();
                    return false;
                }

                this.Start();
                return this.IsRunning;
            }
        }

        // Stops the pulses now and leaves the virtual pad on; the game's next vibration change starts them again.
        // Why: a game that crashes or freezes mid-rumble never sends "stop", and switching the pad off instead would
        // also take the controller away from a game that is still running. [Claude Opus 5.5, 2026-12-09]
        public void StopPulses()
        {
            this.Silence();
            RumbleLog.Info("Rumble stopped by the Stop rumble action");
        }

        public void Dispose()
        {
            lock (this._lifecycle)
            {
                lock (this._gate)
                {
                    this._disposed = true;
                }

                this._pad.Stop();
            }

            this._timer.Dispose();
        }

        // Runs on the VIIPER worker thread each time a game changes the vibration it asks for.
        // left = large (low frequency) motor, right = small (high frequency) motor, both 0-255.
        private void OnFeedback(Byte left, Byte right)
        {
            var strength = Math.Max((Int32)left, (Int32)right);
            var level = this.LevelFor(strength);

            if (this._settings.VerboseLog)
            {
                RumbleLog.Info("game rumble left=" + left + " right=" + right + " -> level " + level);
            }

            lock (this._gate)
            {
                if (this._disposed)
                {
                    return;
                }

                if (!this._seenRumble && level != LevelSilent)
                {
                    this._seenRumble = true;
                    RumbleLog.Info("First rumble received from a game: left=" + left + " right=" + right);
                }

                var previous = this._level;
                this._level = level;

                if (level == LevelSilent)
                {
                    this._timer.Change(Timeout.Infinite, Timeout.Infinite);
                }
                else if (previous == LevelSilent || level > previous)
                {
                    // New or stronger rumble: pulse right away, but never closer than MinGapMs to the last pulse.
                    var sinceLast = Environment.TickCount64 - this._lastPulseMs;
                    var wait = (Int32)Math.Max(0L, this._settings.MinGapMs - sinceLast);
                    this._timer.Change(wait, Timeout.Infinite);
                }
            }
        }

        // Timer callback: plays one pulse and, while the game keeps asking for rumble, schedules the next one.
        private void OnTick(Object state)
        {
            String eventName;

            lock (this._gate)
            {
                if (this._disposed || this._level == LevelSilent)
                {
                    return;
                }

                eventName = EventFor(this._level);
                this._lastPulseMs = Environment.TickCount64;
                this._timer.Change(this.IntervalFor(this._level), Timeout.Infinite);
            }

            try
            {
                this._raise(eventName);
            }
            catch (Exception ex)
            {
                RumbleLog.Error("Raising haptic event " + eventName + " failed", ex);
            }
        }

        private void Silence()
        {
            lock (this._gate)
            {
                if (this._disposed)
                {
                    return;
                }

                this._level = LevelSilent;
                this._timer.Change(Timeout.Infinite, Timeout.Infinite);
            }
        }

        private Int32 LevelFor(Int32 strength)
        {
            if (strength < this._settings.MinStrength)
            {
                return LevelSilent;
            }

            if (strength <= this._settings.WeakMax)
            {
                return LevelWeak;
            }

            if (strength <= this._settings.MediumMax)
            {
                return LevelMedium;
            }

            return LevelStrong;
        }

        private Int32 IntervalFor(Int32 level)
        {
            switch (level)
            {
                case LevelWeak:
                    return this._settings.WeakIntervalMs;
                case LevelMedium:
                    return this._settings.MediumIntervalMs;
                default:
                    return this._settings.StrongIntervalMs;
            }
        }

        private static String EventFor(Int32 level)
        {
            switch (level)
            {
                case LevelWeak:
                    return RumbleEvents.Weak;
                case LevelMedium:
                    return RumbleEvents.Medium;
                default:
                    return RumbleEvents.Strong;
            }
        }
    }
}
