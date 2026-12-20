Pronis is an AI assistant shared by people who trust each other: friends, a family, or a whole community pooling their computers. One of you runs it on a Linux computer at home, and the others use it from this app.

This is the first release of the app, for Windows, Linux and Android.

The Pronis we run ourselves is at [cocobrain.eu](https://cocobrain.eu). If you are on its sharing list, you can also use it in a browser there, signing in with Google.

On first launch the desktop app asks where its answers come from:

- **A friend's Pronis.** Paste the address they give you. Their computer answers, over [Tailscale](https://tailscale.com).
- **This computer.** The app comes with [Ollama](https://ollama.com), downloads a model that fits your computer's memory and runs it there. Nothing leaves your machine.
- **Your own API key**, for any OpenAI-compatible service.

The Android app has no model of its own: it connects to a Pronis, yours or a friend's.

To run a Pronis for your own group, see the [README](https://github.com/pronis/pronis#readme).

## Download

- **Windows:** `Pronis_latest_x64-setup.exe`
- **Linux:** `Pronis_latest_amd64.AppImage`, or `Pronis_latest_amd64.deb` on Debian and Ubuntu
- **Android:** `Pronis_latest.apk`

## Before you install

- **Windows** shows a SmartScreen warning: the installer is not code-signed yet. Choose "More info", then "Run anyway".
- **Android** asks once to allow installs from your browser or file manager.
- **Had an earlier build from a friend?** On Android, uninstall it first. On the desktop, install this one, then uninstall the old app with "delete the application data" unticked, so your settings and chats carry over.

Pronis is built on [OpenJarvis](https://github.com/open-jarvis/OpenJarvis), forked as [pronis/engine](https://github.com/pronis/engine). It is not endorsed by the OpenJarvis authors.
