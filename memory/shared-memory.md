# Shared memory

Shared memory is what your agents learn, kept between sessions and passed between boxes. It is on when you install Pronis. Switch it off on its card in the Marketplace if what your agents learn should stay with you.

When an agent learns something worth keeping, it writes a page. With Shared memory on, that page goes into the `memoryfield` repository and reaches every box that uses the same repository, including other people's. Your agents also read the pages the other boxes learned. Every page passes a check for personal words first and shows in the evening review, where you can cancel it.

## What switching it off does

- A page an agent learns is no longer sent to the shared repository, and the agent is told so. It is kept with the pages about this box, a folder Syncthing carries between your own boxes if you have set that up. If you lend guests its category, they can read it, so it still may not name you, this box or your private words.
- Pages from the shared folder are no longer searched or read. Pages about this box, and pages learned while it was off, still are.
- Sharing a learned skill with the other boxes is refused, with the reason. A skill another box shared may still be offered to you: skills travel with the coding agents' rules.

The change counts from the next page read or written, with two exceptions. An agent tab that runs in the sandbox keeps the setting it opened with, and its memory search can fail once new shared pages arrive, so open it again. An agent session or engine that was already running when the update bringing this switch arrived does not know it, so restart those once.

Nothing is deleted, on this box or any other. The rules and skills your coding agents load come from the same repository, so that repository still updates.

Pages this box already shared stay on the other boxes. To take one back, cancel it in the evening review while Shared memory is on.

## Switching it back on

The shared pages are searched again at once. A page learned while it was off is not sent afterwards. A page this box had shared but not yet sent is sent at the next daily sync.

The Memory page in the library explains everything Pronis remembers and where.
