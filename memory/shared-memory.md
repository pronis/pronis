# Shared memory

Shared memory is what your agents learn, kept between sessions and passed between boxes. It is on when you install Pronis. Switch it off on its card in the Marketplace if what your agents learn should stay on this box.

It has two parts.

- **Shared pages.** When an agent learns something worth keeping, it writes a page. With Shared memory on, that page goes into the `memoryfield` repository and reaches every box that uses the same repository, including other people's. Your agents also read the pages the other boxes learned. Every page passes a check for personal words first and shows in the evening review, where you can cancel it.
- **anneal.** The engine's store of past episodes (`~/.local/state/pronis/anneal/`), and the hourly job that compresses it, which is off until you switch it on in the Background panel.

## What switching it off does

- A page an agent learns is written on this box only. It is not committed or sent anywhere, and the agent is told so.
- Pages from the shared folder are no longer searched or read. Pages about this box, and pages learned while it was off, still are.
- Sharing a learned skill with the other boxes is refused, with the reason.
- The engine stops using anneal the next time it restarts, and the hourly job leaves the Background panel. Claude Code's own anneal memory is a different store and is not touched.

Nothing is deleted, on this box or any other. The rules and skills your coding agents load come from the same repository, so that repository still updates.

Pages this box already shared stay on the other boxes. To take one back, cancel it in the evening review while Shared memory is on.

## Switching it back on

The shared pages are searched again at once. A page learned while it was off stays on this box; it is not sent afterwards. A page this box had shared but not yet sent is sent at the next daily sync.

The Memory page in the library explains everything Pronis remembers and where.
