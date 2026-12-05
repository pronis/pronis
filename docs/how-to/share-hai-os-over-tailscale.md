# Sharing a Pronis box over Tailscale

The goal: a small number of trusted people reach one machine of yours over a private network, and only the one port that serves them, without touching the public internet. The git repositories are not part of it: they live on GitHub, under `github.com/pronis`, and a newcomer clones them from there (`docs/tutorials/first-box.md`).

What you share is the model-sharing door (`docs/sharing.md`). Tailscale decides who can reach the machine in the first place; the Sharing panel decides who the door answers. Both are needed.

## The access policy

Admin console, **Access controls**. This replaces the file entirely. `box` is the machine that runs the door; replace its address with the one the admin console shows for it.

```json
{
  "hosts": {
    "box": "100.64.0.1"
  },

  "groups": {
    "group:owner": ["your-login@github"],
    // Members who also borrow the model. Accepting a tailnet invite does not
    // add anyone here; add the login by hand.
    "group:collab": ["member-login@github"]
  },

  "grants": [
    // The owner's own devices reach each other on every port.
    { "src": ["group:owner"], "dst": ["*"], "ip": ["*"] },

    // Every other member reaches only devices they themselves own.
    // Never widen this to "dst": ["*"] — invited users land in
    // autogroup:member exactly like the owner does.
    { "src": ["autogroup:member"], "dst": ["autogroup:self"], "ip": ["*"] },

    // Guests: everyone who accepted a share link of this machine reaches the
    // model-sharing door (docs/sharing.md) and no other port. Only logins
    // listed in the Sharing panel get an answer; everyone else gets 403.
    { "src": ["autogroup:shared"], "dst": ["box"], "ip": ["tcp:18710"] },

    // Members who also borrow the model.
    { "src": ["group:collab"], "dst": ["box"], "ip": ["tcp:18710"] }
  ],

  // An empty ssh block denies Tailscale SSH everywhere. Stated rather than
  // omitted so that an audit of this file finds an answer, not a silence.
  "ssh": []
}
```

Tailscale denies by default, so there is no rule to write for everything that is not listed. The two ways of letting a person in produce different sources:

- A tailnet user invite makes a member. They take one of the plan's user seats, land in `autogroup:member`, and reach nothing of yours until their login is added to `group:collab` by hand.
- A node-share link makes a guest. They stay on their own free tailnet, take no seat, see this one machine, and become `autogroup:shared`, which the policy admits on the door's port 18710 and nowhere else. That route is for everyone who only borrows the model, and it is the one to prefer.

Do not tag the machine. Tagging transfers ownership of a node from the user to the tailnet, which removes it from the owner's own devices, so it could no longer open a connection back to them. A host alias pinned to its Tailscale IP is the right tool; update the alias if the node is ever deleted and re-added, since that reassigns the IP.

## Adding a guest

1. In the admin console, open **Machines**, find this machine, open its menu and choose **Share**. Send the invitation by email from that dialog, or copy an invite link and send it yourself. A link works once unless you make it reusable, and an unused one expires after 30 days. Treat it like a password.
2. The guest opens the link, signs in to their own Tailscale account (creating a free one there if they have none) and accepts. They can accept from any account, not only the address you mailed.
3. The **Share** dialog now shows the login they accepted with. Add exactly that login to the Sharing panel's guest list (`docs/sharing.md`), with their daily limit. The panel then reads "admitted" beside them once one of their devices is online.

To take the access back, remove them from the Sharing panel (the door refuses their next request) and revoke the share from the same **Share** dialog (their devices can no longer reach the machine at all).

## Moving an invited member to a share link

A member invited before guests moved to share links holds a seat. Tailscale lets only the owner or an admin of a tailnet accept a share, so a member of yours cannot accept one while still a member. The steps below follow from that rule and have not been run here yet; do the first move with the person beside you.

1. Remove them on the **Users** page of the admin console. Their devices leave your tailnet and the seat is free.
2. On their device they sign in to Tailscale again with the same account, which now opens a tailnet of their own.
3. Send them a share link and continue as in "Adding a guest". Their login is unchanged, so their row in the Sharing panel and their usage stay as they were.
4. Take their login out of `group:collab`.

## Verify

On the machine that runs the door:

```sh
tailscale funnel status     # must read "tailnet only": nothing is published to the public internet
ss -ltnp | grep 18710       # run this OUTSIDE the bash sandbox: a sandboxed ss
                            # has its own netns and reports an empty table
```

From another device on the tailnet, or from a guest's device after it accepted the share, the door answers on the machine's Tailscale name at port 18710; a login not in the Sharing panel gets a 403, which proves the door is reached and refusing.

## Seat count

Adding people as tailnet members consumes user seats, which the free Personal plan limits. Check the **Users** page in the admin console before assuming an invitation will land. Node sharing has no such cost and scopes a person to a single machine automatically.
