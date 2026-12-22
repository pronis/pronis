Pronis is an AI assistant shared by people who trust each other: friends, a family, or a whole community pooling their computers.

It is meant both for people who like to experiment and for people who just want an assistant that works, so it comes in two forms:

- **The full Pronis** runs on a Linux computer: the cockpit, research, mail, coding agents, and sharing with your group. On Windows or a Mac it runs in a Linux virtual machine ([how](https://github.com/pronis/pronis/blob/main/docs/how-to/run-in-a-vm.md)).
- **The app** is the simpler way in. It stays close to the OpenJarvis desktop app it comes from, with what you would expect from a modern application: it updates itself, it has a phone version, and it can use a friend's Pronis instead of a model of your own, on top of the AI improvements.

The whole project is built around getting more out of local AI, small models included: the README explains [how](https://github.com/pronis/pronis#how-it-gets-the-most-out-of-a-small-model). This includes a more advanced research algorithm and general behavior whilst also making it do a lot which you can see instead of just giving you an answer.

This is the first release of the app, for Windows, Linux and Android.

The Pronis we run ourselves is at [cocobrain.eu](https://cocobrain.eu). If you are on its sharing list, you can also use it in a browser there, signing in with Google. If you're not on the list yet, just ask me.

On first launch the desktop app asks where its answers come from:

- **A friend's Pronis.** Paste the address they give you. Their computer answers, over [Tailscale](https://tailscale.com).
- **This computer.** The app comes with [Ollama](https://ollama.com), downloads a model that fits your computer's memory and runs it there. Nothing leaves your machine.
- **Your own API key**, for any OpenAI-compatible service.

The Android app has no model of its own: it connects to a Pronis, yours or a friend's.

To run a Pronis for your own group, see the [README](https://github.com/pronis/pronis#readme). Or just talk to me.

## Download

- **Windows:** `Pronis_latest_x64-setup.exe`
- **Linux:** `Pronis_latest_amd64.AppImage`, or `Pronis_latest_amd64.deb` on Debian and Ubuntu
- **Android:** `Pronis_latest.apk`

## Before you install

- **Windows** shows a SmartScreen warning: the installer is not code-signed yet. Choose "More info", then "Run anyway".
- **Android** asks once to allow installs from your browser or file manager.

Pronis is built on [OpenJarvis](https://github.com/open-jarvis/OpenJarvis), forked as [pronis/engine](https://github.com/pronis/engine). It is not endorsed by the OpenJarvis authors.

