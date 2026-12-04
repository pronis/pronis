---
name: look-first
description: Before a program is built from nothing, find whether an open-source project already does most of it, and say whether to use it, fork it or build. Step 1 of the batman plugin's batman-new skill, kept here so every box's coding lane has it.
---

# Does it exist already?

Search before a line is written. A project that already does the job, under a licence that lets it be reused, saves the whole run; a gap that is real is worth building.

- Search GitHub for the idea in its own domain words, one idea per search: the program's kind ("vulkan pbr renderer"), then its key parts ("gltf viewer vulkan", "image based lighting"). A search ANDs its words, so a whole sentence finds nothing.
- Search the web for the obvious name and the obvious phrasing of the goal: tutorials and samples often live in one well-known repository.
- Open the most promising results: the description, the README, the licence, when it was last pushed, how many stars. A popular, recently pushed, permissively licensed project beats a closer match nobody maintains.

Keep the closest three, and for each say in one line what of the goal it already does and what it lacks. Then give the verdict:

- **USE**: one of them does this already. Build it, check it, adjust it.
- **FORK**: one of them is most of it: its core works, and the gap is a part, not the whole. Start from its code and add the rest.
- **BUILD**: the closest one does not do something the goal needs, and that gap is the program. Build it, with the three as references.

A licence decides whether USE or FORK is possible at all: a project with no licence, or one whose licence is not among those you were told are allowed (a copyleft or non-commercial licence usually is not), cannot be the starting point, however close it is. Name it as a candidate and say BUILD.
