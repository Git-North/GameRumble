# First run: about ten minutes

On the Windows PC with the MX Master 4. Nothing here has been tried on a real setup yet, so write down what differs.

## Before you start

- Mouse connected. **Logi Options+** installed, opened once and up to date
  ([download](https://www.logitech.com/software/logi-options-plus)). In it: MX Master 4, **Haptic Feedback**, on.
- Save your work: Windows restarts once, and USB devices pause for a moment during one install.
- Make a restore point (search Windows for "Create a restore point", then **Create**).

## Steps

1. On the [project page](https://github.com/Git-North/GameRumble): green **Code** button, **Download ZIP**. Right-click the
   file, **Extract All**, to a folder you will keep, such as `C:\GameRumble`.
2. Double-click **Install.cmd**. If Windows warns about it: **More info**, **Run anyway**.
3. Answer `y` to what it asks to install (.NET from Microsoft, the usbip-win2 driver), and click **Yes** when Windows
   asks. In the usbip-win2 installer keep the defaults, and let it restart the PC.
4. After the restart, double-click **Install.cmd** again.
5. When it says so, hold the mouse and press Enter. **You should feel about a second of quick, hard buzzing.** Answer `y`.
6. In Options+: MX Master 4, pick a button or the Actions Ring, **Installed Plugins**, **Game Rumble**, **Rumble test**.
   Use it: **three taps, soft, medium, hard.**
7. Put **Stop rumble** on a button too. It ends buzzing that a crashed game leaves behind.
8. Optional: start a game that rumbles with a controller. Some games only rumble the controller you are playing with,
   so silence here is not a failed install.

## If a step fails

| What happens | What to do |
|--------------|------------|
| It says something is MISSING | Do what the line says, then run Install.cmd again |
| "The plugin did not build" | Stop. Send a photo of the window |
| "The virtual controller did not appear" | Restart the PC and run Install.cmd again |
| "The test vibration did not reach the plugin" | Unplug other game controllers and run it again |
| No buzz, although it says the plugin received it | Check **Haptic Feedback** in Options+, restart Options+, run it again |

To undo everything: open a terminal in the folder and run `.\Install.cmd -Uninstall`.

## Send back

- A photo of the install window, and one sentence on what you felt.
- From `%LOCALAPPDATA%\GameRumbleHaptics` (paste that into the Explorer address bar): `rumble.log`, `settings.json`.
- From `%LOCALAPPDATA%\Logi\LogiPluginService\Logs\plugin_logs`: the files with GameRumble in their name.
