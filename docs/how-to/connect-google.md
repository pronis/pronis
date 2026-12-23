# How to connect your Google account

This guide connects Gmail, Google Drive, Google Calendar, Google Contacts and Google Tasks to the assistant with one Google sign-in. Afterwards your agents can search your Drive files, read your calendar and add events, find a contact, and read or draft mail, all from your own box.

## Why Google needs an app first

Google lets a program read your account only through a Google "app": a client ID and secret registered in a Google Cloud project. When you sign in, Google's consent page names that app and asks you which services it may use. Pronis does not come with a published app of its own. Publishing one for Gmail would mean a paid security review by Google, so for now there are two ways to get one:

- **The owner's app.** If the person who runs your Pronis box already made an app, put it on the box, or use the guest app they built, and all you do is sign in. Their app is in Google's _Testing_ status. That means it serves at most 100 people, each one added by name to its list of test users, and Google ends each sign-in after 7 days, so you sign in again once a week.
- **Your own app**, made once in about ten minutes by following the steps below. It is yours alone, has no 100-person limit, and has the same 7-day limit while it stays in Testing.

## Use the owner's app on a box

The app is a file Google lets you download, `client_secret_….json`. On a Pronis box it lives at `~/.config/pronis/google-client.json`; the engine reads it from there, and the guest app's build embeds it. To use it on a second box of your own, copy that file to the same path there (it is a secret: copy it over a private channel, never through a shared folder or a git repository), then restart the engine with `systemctl --user restart pronis-gateway`.

To let a friend sign in with it, add their Google address as a test user: in the Google Cloud console, open your project, then **Google Auth Platform**, then **Audience**, and add the address under **Test users**.

## Make your own app

1. Open the [Google Cloud console](https://console.cloud.google.com/) with your Google account and create a project (the name is for you only, for example "My assistant").
2. Turn on the five services. Under **APIs & Services**, then **Library**, search for each one and choose **Enable**: Gmail API, Google Drive API, Google Calendar API, People API (for contacts) and Google Tasks API. A service you leave off cannot be read.
3. Describe the app. Open **Google Auth Platform**. Under **Branding**, give the app a name and your email address. Under **Audience**, choose **External**, and under **Test users** add your own Google address (and anyone else who will sign in with this app).
4. Make the client. Under **Clients**, choose **Create client**, set **Application type** to **Desktop app**, and create it. A Desktop app accepts the sign-in coming back to your own computer at any port, which is what the assistant needs.
5. Download it. Choose the download button next to the client to get the `client_secret_….json` file.
6. Give it to the assistant. On a Pronis box, save the file as `~/.config/pronis/google-client.json` and restart the engine as above. In the Pronis app with no box behind it, open **Data Sources**, open any Google card, and paste the client ID and client secret from the file.

## Sign in

Open a new chat. Under the greeting, the **Mail**, **Calendar** and **Files** cards show what is connected, and **Sign in with Google** appears as soon as the box has an app. Choose it, pick your account, and on Google's consent page leave every service ticked that you want the assistant to use. Google warns that the app is not verified: that is expected for an app in Testing, and **Continue** goes on. One sign-in connects all five services, and the **Data Sources** page then shows each of them as connected. Every service you left ticked starts copying into the assistant's knowledge store at once, and from then on syncs again every five minutes.

If you untick a service on the consent page, that card stays unconnected and its tools stay off. To add it later, sign in again and tick it.

## When it stops working

- **Google answers stop after a week.** That is Google's 7-day limit for an app in Testing: the next sync notices, the cards read as not connected, and **Sign in with Google** is back under a new chat's greeting. What was already copied stays. Sign in again; do not use **Disconnect**, which also deletes what was copied.
- **"Access blocked: this app has not completed the Google verification process".** Your address is not on the app's test-user list. Ask whoever owns the app to add it, or make your own.
- **"redirect_uri_mismatch".** The client is a **Web application** instead of a **Desktop app**. Make a Desktop client as in step 4.
- **A service answers "has not been used in project … or it is disabled".** Turn it on as in step 2. It takes a minute or two to take effect.
