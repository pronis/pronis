# Security policy

Pronis runs on your own computer with access to your mail, notes, files and, when you switch it on, your mouse and keyboard. A flaw in it can expose a lot, so please report one privately.

## Reporting a vulnerability

Do not open a public issue. Use GitHub's private reporting instead: on the repository the problem is in, open the **Security** tab and press **Report a vulnerability** (for this repository: <https://github.com/pronis/pronis/security/advisories/new>). If you are not sure which repository it belongs to, report it here.

A useful report says:

- what an attacker can do, and from where (a web page the assistant reads, a message in a chat, a friend's box on the tailnet, a local user);
- the steps to reproduce it, with the commit you tested;
- what you expected to stop it.

Pronis is maintained by one person. You should get a first answer within two weeks. A fix lands as an ordinary commit, and the advisory is published once it has, crediting you unless you ask not to be named.

## What counts

The threat model, [`machine/THREAT_MODEL.md`](machine/THREAT_MODEL.md), says what Pronis tries to protect and against whom. In particular, these are vulnerabilities:

- an action that should put an approval card in the cockpit (installing software, a mail draft, a desktop input, coding work) running without one;
- the trust dial, or the lock on its _unsafe_ position, being moved by anything other than you;
- a model call reaching a cloud provider without passing the context proxy, or past its spending caps and redaction;
- a friend you lend your model to over Tailscale reaching anything beyond that model and its daily limit;
- text the assistant reads (a web page, a mail, a chat message) making it act beyond what the dial allows;
- a secret or token leaving the box.

Not in scope: an attacker who can already run code as your user account, the content of a model's answers on their own, and the third-party apps Pronis installs (report those to their projects).

## Supported versions

There are no releases yet: only the latest commit on `main` of each repository is supported.
