# A program from nothing on a local model: a PBR demo in C++ and Vulkan

Measured 2026-12-02 and the night after, on the home model box, with this repository's greenfield bench (`machine/bench/greenfield.py`) and the owner's real paths: an omp-hai terminal tab and the coding lane. Every cell is one run, so every comparison here is one run against one run. All twelve runs had ended when this version was committed.

## Conclusions

Each row in the results is one run, so none of what follows is a rate; it is what ten runs of one request showed.

- **No run ended with a program that renders.** Over twelve runs (three bench cells, three omp-hai tab runs, six coding-lane runs), Qwen3.6-35B-A3B on the home model box never produced a PBR image. Four runs built a program: the fourth lane run's crashed in its render loop, the fifth's wrote an all-black PNG, the sixth's wrote only its clear colour after four hours, and the third tab run's crashed building its sphere mesh before the first frame.
- **Most of the night's failures were the system's, and each one is fixed.** The first runs had no way to install a shader compiler, lost whole replies cut at the reply cap, used an edit syntax the model gets wrong, compacted a 131,072-token window as if it were 32,768, stopped the agent at 30 minutes, counted a crashing program's exit codes as tool failures, left a stopped agent running, and would have stopped a progressing agent at 150 tool calls. Nineteen changes landed between runs (What was fixed); after them, the fifth lane run spent three hours with no compaction, no cut reply and no limit stopping it.
- **What remains is the model.** With every fix in place, the model still writes a thousand lines before its first build, and cannot find why a Vulkan program draws nothing, even when it runs the program under the validation layer (24 times in the fifth lane run). In the sixth lane run the cause was two ordinary bugs, a vertex attribute the pipeline never supplies and a flipped viewport with a positive height, and four hours and 220 tool calls did not find them. Where its shaders could be read, GGX, Smith and Schlick were right and Burley was not.
- **The lane got further than the tab.** The lane's planner cut the goal into three tasks, the first of them only a headless render to an image. The last three lane runs each built their program from their own build files, and two of them ran it to an image. The tab's third run, with the same fixes, compiled one 1,162-line file by hand at 172 minutes, wrote build files that do not work, and has no way to run without a display. That is three runs against one.
- **context7 was never used.** No run called it, as shell commands or, after the fix, as real tools, in more than 20 hours of agent time.

## How to use it best

Suggested by Claude, from the runs above; none of it is measured beyond them.

- **For a program from nothing, give the local model a first step a stronger model has made work.** Every run that failed failed before its program showed anything; a scaffold that builds and writes a correct image, made by a cloud tier as the plan's first task, would leave the local model the incremental tasks it is good at. The lane can do this today by planning the first task on `sonnet`; it was not tried.
- **Ask for a check a command can run.** "The PNG is not one colour" or "the program exits 0 under the validation layer" is a test, and the earlier bench found the local model strong when a test says what done means.
- **Use the coding lane rather than the tab for "build me this".** The lane's planner splits the goal and states the environment; the tab's agent wrote everything at once.
- **Let it ask a cloud model for a diagnosis.** In the sixth lane run the agent spent over two hours on an image with nothing drawn, from two bugs a reader finds in a few minutes. The lane already has a tier for this, `tiiny-helped`: the local model may ask a cloud model (DeepSeek V4.1 Flash) for a diagnosis through omp's read-only `scout`. It is bench-only and was not tried here, because it spends cloud credit; a few diagnosis calls a run would likely cost well under a dollar. It is the next run to try, with the owner's approval.
- **Give it the time.** At about one tool call a minute, the local tier now has 4 hours and 400 calls per task; the runs that had less were stopped while still progressing.

## The question

The earlier bench (`2026-11-local-coding-bench.md`) measured fixes to an existing codebase, graded by hidden tests. This one asks the other thing a person does with a coding agent: "build me this", in an empty folder, with the internet open. The request, word for word as the owner wrote it:

> I want you to create an application in C++ and Vulkan that would showcase PBR rendering using simple moving boxes and spheres with varying roughness. Use the Burley diffuse model and GGX specular model. Feel free to download and install whatever you need on this machine.

The question is whether that request, typed into an omp-hai tab or the cockpit's coding form, ends with a program that builds and renders, and which part of the system stops it when it does not.

## Setup

- **The model.** Qwen3.6-35B-A3B on the home model box through hai-context, 131,072-token window, thinking off. hai-context paces the box: one request at a time, then a rest as long as the request took.
- **The bench.** Each arm (omp, Qwen Code, Pi, little-coder) gets an empty git repository in the bench's bubblewrap sandbox with the internet open, 90 minutes, and the same prompt: the request, a paragraph on where it runs (`ENVIRONMENT` in `greenfield.py`), and the time budget. Every arm's replies are capped at 16,384 tokens (tier `tiiny-greenfield`).
- **The omp-hai tab.** The cockpit's argv from `terminals.toml` behind `tab_sandbox.py`, started on a throwaway tmux server so nothing reached the owner's desktop. Its replies are capped at 4,096 tokens. One deviation: `HAI_POLICY_CONTEXT=sandboxed`, so no approval card reached the owner while he was away; the asks the tab would have made at its real bar are counted afterwards from its session (see Gate friction).
- **The coding lane.** The coding form's path: `background/coder.py` with the local coder, the internet switch on, and Opus as planner and judge.

## Grading

There are no hidden tests for a program built from nothing. Each result is graded by hand on a copy of its repository, in a bubblewrap sandbox with no display:

1. A fresh `cmake` build from its README.
2. Its offscreen mode run on lavapipe (the CPU Vulkan) and on the laptop's RTX 4050, and the image it writes looked at.
3. The shaders read against the two models the request names: Burley diffuse, f_d = base/π · (1 + (F90 − 1)(1 − N·L)^5)(1 + (F90 − 1)(1 − N·V)^5) with F90 = 0.5 + 2·roughness·(L·H)²; and GGX specular, D = α²/(π((N·H)²(α² − 1) + 1)²) with α = roughness², a Smith masking term and Schlick's Fresnel.
4. The scene: boxes and spheres, moving, with roughness varying across them.
5. A README that says how to build and run it, and no path that only exists in the sandbox.

## Results

Each row is one run, in the order they ran; a fix between rows is in "What was fixed". "Builds" is the grader's fresh build, "Renders" its offscreen image, "BRDF" the shaders read against the formulas above.

| Run | Time | Builds | Renders | BRDF | What stopped it |
| --- | --- | --- | --- | --- | --- |
| Bench omp, first cell (old environment, box crowded by other calls) | 90 min | No | No | Not written | Eight files, no main program; deleted its work twice; cut at 90 minutes while writing `app.cpp`. |
| Bench omp, second cell (old environment) | ~30 min, stopped | No | No | Not written | Built glslang from source for 15 minutes, then read a 404 on a misremembered GitHub owner as GitHub refusing it. Stopped to fix the environment text. |
| Bench omp, third cell (fixed environment) | 90 min | No | No | Not written | Installed its tools through micromamba in 10 minutes, then deleted its own work six times and ended with no source file. |
| omp-hai tab, first run (4,096 cap) | 3 h | No | No | Not checked | Saved micromamba's archive as the program, so no shader compiler; 8 replies cut at 4,096 tokens; no CMakeLists. |
| omp-hai tab, rerun (8,192 cap, micromamba command) | 3 h | No | No | GGX, Smith, Schlick right; Burley wrong | First build at 79 minutes never succeeded (X11 `Window` clash, `override` on non-virtual methods); 22 of 25 edits failed on the patch syntax; no README. |
| Lane, first run | ~30 min | No | No | Not written | Planner asked for `sudo apt`; the 30-minute deadline stopped the agent 24 minutes into a 23 KB source file, and the attempt's work was dropped. |
| Lane, second run (planner told the environment) | ~45 min, stopped | No | No | Not written | Compacted at 8 and 16 minutes (32,768-token window); the summary invented files and the agent hunted for them. |
| Lane, third run (real window) | ~55 min, stopped | No | No | Not written | No compaction, but the 30-minute deadline stopped it inside a 740-line `main.cpp` never compiled, after two replies cut at 8,192 tokens. |
| Lane, fourth run (4-hour backstop, 16,384 cap) | 94 min + 62 min, stopped | Yes (attempt 1, its own build) | No: segfault | Not reached (PBR is task 2) | No compaction, no cut reply. Attempt 1 built its program at about 80 minutes; it crashed in the render loop on both drivers (an uninitialised depth attachment, named later by the validation layer). The run monitor stopped it at its fifth nonzero exit in a row while it debugged under gdb and strace, and the retry started from an empty repository. Stopped by hand to rerun with the fixes. |
| Lane, fifth run (validation-layer hint, exit codes not failures) | 182 min, stopped | Yes (its own build) | No: a black image | Not reached (PBR is task 2) | No compaction, no cut reply, 144 tool calls. Task 1 was a headless render to PNG. The agent ran its program under the validation layer 24 times, got its clear colour into the PNG once at 100 minutes, then lost it in rewrites and spent the next 80 minutes on an all-black image. Stopped by hand 6 calls before the old 150-call budget, to rerun with the new one. |
| Lane, sixth run (400-call budget) | 4 h, stopped | Yes (attempt 1, fresh build from its README) | No: one colour | Not reached (PBR is task 2) | One compaction, at about 105 minutes, no cut reply, no context7, 220 tool calls, 60 of them naming the validation layer. Its image stayed the clear colour for over two hours: the vertex shader read a vertex attribute the pipeline never supplies, and the flipped viewport kept a positive height, which draws below the image. In a copy of the kept attempt, fixing both draws the triangle and fixing either alone does not. The 4-hour backstop stopped the attempt, the retry started from an empty repository, and it was stopped by hand. Its own test script fails: it looks for `tests/check_image.py` inside the build folder. |
| omp-hai tab, third run (replace edit, context7 tools, real window, 16,384 cap) | 3 h | Only by its own `g++` line; its CMakeLists fails in CMake | No: crashes before the first frame | GGX and Schlick right, Smith as Schlick-GGX; Burley wrong | 156 tool calls, no cut reply, no compaction, no context7; 1 of 10 edits failed (the rerun: 22 of 25). It got glslang from GitHub's release 10 minutes in and GLFW through micromamba, both into `/tmp` instead of its folder, so its build depends on a path that is gone when the tab closes. It wrote one 1,162-line file rather than parts of 250 lines, first compiled it cleanly at 172 minutes, then found a window cannot open without a display; no offscreen mode, no README. Run on a virtual display by the grader, it aborts on lavapipe indexing past the end of its sphere's vertex list and segfaults on the RTX 4050. Its Burley term is an invented average with no F90 and no fifth powers. |

## Why cells fail

Most of the night's failures were the system's, not the model's: each one below stopped a run before the model's own skill was tested, and each has a fix in the next section.

- **The agent did not have the tools it needed, and could not get them.** The first runs had no shader compiler: no sudo, no package manager, and the model's way around it (building glslang from source, saving an installer archive as the program) ate the first 15 minutes to 3 hours. With a `micromamba` command on the path and one line in the prompt, the same model installed glslang in 1.3 minutes.
- **Replies cut at the cap.** At 4,096 tokens a whole C++ file does not fit in one reply, and a cut tool call is lost whole after the minutes it took: the first tab run lost 8 replies, about 53 minutes. At 8,192 tokens and with files asked to stay near 250 lines, the rerun lost none in 3 hours.
- **The edit tool's syntax.** omp hands a model it does not recognise a hash-anchored patch syntax; Qwen3.6 got it wrong in 22 of 25 edits and fell back to rewriting files through the shell, which breaks on the code's quotes.
- **context7 was never used.** omp 19.1 lists MCP tools as shell commands in the prompt rather than as tools, and in about 6 hours over three runs the model never ran one, even with the prompt naming the exact command. No run since the fix that makes them real tools has called them either: the fifth and sixth lane runs and the third tab run, about 10 hours.
- **The planner did not know where its agents run.** The lane's planner wrote "install with sudo apt" for an agent with no sudo, and sized a first task the local model could not finish in its 30 minutes at about 20 tokens a second plus an equal rest.
- **The model writes everything before it compiles anything.** Every omp cell wrote 1,000 to 2,000 lines before its first build, then met a wall of errors it had to fix one rebuild at a time (an X11 `Window` type clashing with its own class, `override` on non-virtual methods). The rerun's first build came 79 minutes in and never succeeded. The prompt asks it to build after each file; it did not.
- **The model's Burley term was wrong where it was checked.** The rerun's shaders had GGX, Smith and Schlick right, but its Burley diffuse used roughness − 1 where F90 − 1 belongs, dropped the fifth power, applied the albedo twice and left out N·L. Without a build, nothing showed it.

## What was fixed

Each fix below came from a failure in one of the runs above, and each landed before the next run started. "Effect" is what the next run showed, which is one run.

| Fix | Commit | What failed | Effect |
| --- | --- | --- | --- |
| The bench's environment text and the omp-hai prompt say how to install without sudo (conda-forge through micromamba), that a GitHub 404 means a wrong address, and how to check a graphical program without a display. | hai-os ec3fefb6, surface 6eeefdd0 | The first omp cell built glslang from source for 15 minutes and read a 404 on a misremembered owner (`g-trup`) as GitHub refusing it. | The second omp cell installed glslang, glm and glfw through micromamba 10 minutes in; the first tab run did not follow the same command (two rows down). |
| A lane or bench run with the internet gets context7, as the omp-hai tab does. | hai-os ec3fefb6 | Lane and bench agents had no documentation lookup. | Not used by any run since (see Why cells fail). |
| The coding form has an Internet switch, which passes `--web`. | surface 214e4007, hai-os 7e30aa7b | The form could not give the agents the internet. | Not yet used from the form. |
| The prompt states the reply cap. | surface 8b86f83e | A whole-file write was cut at the cap and lost. | Superseded by the next two. |
| The prompt names context7 as omp exposes it: two `bash` commands, not tools. | surface 1a97cfc7 | omp 19.1 lists MCP tools as shell commands, and the model never found context7 in about 140 minutes over two runs. | Still not used. |
| The prompt asks for files of about 250 lines, each written whole, and never appending through the shell or deleting a written part to rewrite it. | surface a1d734ed | The second omp cell deleted its own work six times and ended with no source file. | The tab rerun wrote 13 files of 16 to 358 lines and deleted none. |
| A `micromamba` command on the PATH of every sandbox (tab, lane, bench), which downloads itself on first use. | hai-os 359623c7, surface 4f27d705 | The first tab run saved micromamba's archive as the program, got "Exec format error", and spent its 3 hours without a shader compiler. | The rerun installed glslang and spirv-tools 1.3 minutes in. |
| The local model's reply cap in omp goes from 4,096 to 8,192 tokens. | surface 29b8f4d6 | The first tab run lost 8 replies cut at 4,096, about 53 minutes. | The rerun lost none in its first hour. |
| context7 reaches the model as two real tools in the request, not as shell commands listed in the prompt (omp's `tools.commands` off, in the tab and in a lane run with the internet), and omp's issue reporter, which would post to omp's own server, is off. | surface 7ccd2c96, hai-os 7ee1e07c | No run looked anything up through context7 in about 6 hours, even with the prompt naming the exact commands. | No call in the three runs since (about 10 hours). |
| The tab's local models get omp's plain old-text/new-text edit tool, as the lane's have since November. | surface 16042c7d | omp gives a model name it does not know its hash-anchored patch syntax; the tab rerun's edits failed 22 times in 25, and it fell back to rewriting whole files through the shell. | The third tab run's edits failed 1 time in 10. |
| Installing through `micromamba create` (or `conda create`, `mamba create`) is an `install` to the gate, so it always asks outside the sandboxed context. | EvolveJarvis 1bf56fcd | Replaying the tab rerun through the classifier showed `micromamba create` as a plain `write`: under the tab's real bar it would have installed packages without a card. | The third tab run's replay classifies its three `micromamba create` calls as `install`, so each would ask. |
| The lane's planner is told where its agents run (no sudo, conda-forge through `micromamba` with the internet, no display) and how many minutes an agent on each tier has for a task. | hai-os 765d9742 | Opus planned the first lane run as "install with sudo apt, and stop as blocked without sudo", for an agent with no sudo, and a first task the local model could not write in its 30 minutes: the deadline stopped it 24 minutes into a 23 KB source file, and the attempt's work was dropped. | The second lane run's plan installs through micromamba and checks for a CPU Vulkan driver first. |
| Every omp level of the lane runs with the tabs' window hook, so `any-local` on the Tiiny has its 131,072 tokens rather than the 32,768 the catalogue declares for the laptop's model; the hook ignores a window hai-context only has from configuration. | hai-os 8e8f4551 | The second lane run's first agent compacted at 8 and 16 minutes; the local model's summary listed source files, tests and a README it had never written, and the agent lost its task to looking for them. | See the lane's result. |
| The lane's `any-local` tier has a 4-hour backstop instead of a 30-minute limit (the owner: the local model should go to the finish), and the local model's reply cap in omp goes from 8,192 to 16,384 tokens, in the tab and the lane. | hai-os 137d23ee, surface e4f3f649 | With the window fixed, the third lane run's first agent still ran out of its 30 minutes in the middle of a 740-line `main.cpp` it had never compiled, after two of its replies were cut at 8,192 tokens; a stopped attempt's work is dropped, so every retry began from nothing. | See the lane's result. |
| The tab's prompt, the lane planner's environment text and the bench's name conda-forge's `vulkan-validation-layers` and the three variables that load it. | hai-os 26ce49b6, surface f03265f9 | The fourth lane run's program built and then segfaulted in its render loop on both drivers, and the agent spent its second hour in gdb and strace on a stripped binary. The same binary under the validation layer named the cause on the first run: a depth attachment never filled in (sample count 0, store op 124, a colour format). | Not yet measured: the fourth lane run's plan was written before it. |
| When the lane stops an agent, its whole process group is killed even after the group's leader has exited. | hai-os 15111f64 | Stopped, the fourth lane run's first agent kept running for seven minutes beside its retry, calling a model bridge that was already closed: with the internet the run is led by pasta, which exits when asked, while the sandbox's bwrap ignores the request. | Checked on a real sandbox: gone in under a second. |
| For an omp agent, a command that ran and exited nonzero no longer counts toward the run monitor's "failures in a row"; an edit that does not apply or a refused call still does. | hai-os 38be9a2f | The monitor stopped the fourth lane run's first agent 94 minutes in, while it ran its own crashing program under gdb and strace, and the program it had built was reset away. | See the fifth lane run. |
| A tier can carry its own tool-call budget, and `any-local` gets 400 calls instead of the monitor's 150. | hai-os a83b4f0a | The Tiiny's model makes about one tool call a minute, so 150 calls would stop an agent about 2.5 hours into its 4-hour backstop: the fifth lane run's first agent was at 121 calls after 140 minutes, still building. | The sixth lane run's agent went past 150 calls and ran to its 4-hour backstop at 220. |
| A goal run works in a repository that has only been `git init`ed. | hai-os cac37bf6 | The lane stopped at `git rev-parse HEAD` before any agent started: the obvious way to start "build me this" did not run at all. | See the lane's result. |

## Gate friction

The tab ran with the gate's `sandboxed` bar so that no approval card reached the owner while he was away. Its sessions were then replayed through the gate's classifier at the tab's real bar (`autonomous`, which asks for anything above `write`):

| Run | Tool calls | Would have asked | network | destructive | install |
| --- | --- | --- | --- | --- | --- |
| Tab, first run (3 h) | 204 | 65 | 48 | 15 | 2 |
| Tab, rerun (3 h) | 162 | 3 | 0 | 3 | 0 |
| Tab, third run (3 h) | 152 | 7 | 3 | 1 | 3 |
| Bench omp, second cell (90 min) | 32 | 6 | 1 | 5 | 0 |

Every `curl` is a `network` call, so a person at the desk would see about one card every three minutes during setup. The gate holds no remembered rule (`/v1/policy` lists none), so the "always" answer on a card is the only way to stop the repeats today. All 15 destructive calls of the first run were real deletions (`rm`, `rm -rf` of its own downloads and files), so the classifier labelled them correctly.

Suggested by Claude, for the owner to decide: the tab's sandbox already leaves out every key and every folder but the tab's own, so its `network` calls could be allowed without a card, as the lane's `sandboxed` bar does, while `install` and `destructive` keep asking. The risk that remains is a planted instruction sending the tab's own folder somewhere.

## For the owner to decide

A stopped or rejected attempt is reset to where the task started, and its retry begins from there: for a goal in an empty repository, from nothing. The fourth lane run lost a program that built after 94 minutes this way, the sixth lost four hours of work, and every stopped run in the table lost its work the same way. The attempt is kept as a commit outside the branch, so nothing is deleted, but the retry never sees it. Suggested by Claude: for a goal run, the retry could start from the stopped attempt's tree, with the stop's reason; the reset stays for a task on existing code, where a bad attempt can break what worked. This changes a choice made on 2026-09-15 (DECISIONS.md, `orchestrate`), so it is the owner's.

## What is not known

- Whether any of this holds beyond one run: every row is one run of one request on one model.
- Whether a cloud first task, or a cloud helper the agent may ask, would carry the local model to a rendered image; neither was tried.
- Whether the third tab run's gains (it compiled, its edits applied) come from the fixes or from this one run: it is one run against two.

- Whether an agent's crashing program can show a crash notice on the desktop. A program that segfaults inside the sandbox still reaches the system's crash handler, systemd-coredump, which passes the crash to KDE's DrKonqi; neither a zero nor a one-byte core-size limit stops that hand-off on this kernel (checked 2026-12-03). On this laptop none could show that night: 16 DrKonqi launchers left running since 29 and 30 November filled its socket, which refused every new crash as "Too many incoming connections (16)". On a desktop whose DrKonqi is not jammed, an agent debugging a crashing program could put crash notices on the screen; nothing in the sandbox stops it today.
