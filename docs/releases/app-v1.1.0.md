The app can now use a friend's Pronis without Tailscale. If your friend's Pronis has a website, such as [cocobrain.eu](https://cocobrain.eu), enter its address in the app and press **Sign in with Google**. Your browser opens the website, you sign in there with Google, and the app is connected. This works the same on Windows, Linux and Android.

Your friend sees each computer or phone you connected on their Sharing panel and can disconnect any of them there. Taking you off their sharing list disconnects all of them at once. You can sign out yourself in the app's Settings.

Tailscale still works as before. Voice and Talk still need it, because the website does not carry them.

## Also fixed

- The desktop app now runs its own engine, in its own folder, and stops it when you quit. If you used 1.0.0, it keeps your choice of where answers come from; your old chats stay in `~/.openjarvis`.
- In the app, signing in to a friend's website is now one "Sign in with Google" button.
- On Android, the "Layout file" check no longer shows red when there is no layout file.
- When your friend's Pronis refuses a message, for example because you reached your daily limit, the app now says why instead of "Sorry, an error occurred (HTTP 429)."

## Download

- **Windows:** `Pronis_latest_x64-setup.exe`
- **Linux:** `Pronis_latest_amd64.AppImage`, or `Pronis_latest_amd64.deb` on Debian and Ubuntu
- **Android:** `Pronis_latest.apk`

## Before you install

- **Windows** shows a SmartScreen warning: the installer is not code-signed yet. Choose "More info", then "Run anyway".
- **Android** asks once to allow installs from your browser or file manager.

Pronis is built on [OpenJarvis](https://github.com/open-jarvis/OpenJarvis), forked as [pronis/engine](https://github.com/pronis/engine). It is not endorsed by the OpenJarvis authors.
