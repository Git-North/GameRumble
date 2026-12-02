// SPDX-License-Identifier: GPL-3.0-or-later
namespace Loupedeck.GameRumblePlugin
{
    using System;

    // Something that provides a virtual Xbox 360 controller and reports the rumble that games send to it.
    // Two implementations: LibViiperPad (VIIPER embedded in this process, the default) and ViiperPad
    // (a client of a separately running VIIPER server).
    internal interface IPadBackend : IDisposable
    {
        // Raised on a background thread. left = large (low frequency) motor, right = small (high frequency) motor, 0-255.
        event Action<Byte, Byte> Rumble;

        Boolean IsRunning { get; }

        // Starts (and keeps retrying to start) the virtual controller in the background. Returns immediately.
        void Start();

        // Removes the virtual controller and waits briefly for the background worker to finish.
        void Stop();
    }
}
