# Agents and coding

Pronis runs coding agents: in the cockpit's terminal while you watch, and in the coding lane while nobody is at the keyboard. Every run is recorded, and how far an agent may go without asking you is set in one place. This page says which page explains which part.

- [The terminal](terminal.md): the cockpit panel that runs real programs, its launchers, and tabs that outlive a restart.
- [The coding lane](coding-lane.md): how a coding goal is planned by a strong model, carried out by a cheaper one, judged and recorded, with nobody at the keyboard.
- [Running the tests a change can affect](coding-lane.md#running-the-tests-a-change-can-affect): after an edit, one command runs only the tests that used what you changed, for you and for the lane's agents, once you switch its map on.
- [What a local model can code](research/2026-11-local-coding-bench.md): the measured answer, conclusions first. A local model fixes real code well when a test written in advance says what "fixed" means, and how to use the lane best because of it.
- [A program from nothing on a local model](research/2026-12-02-pbr-greenfield-harnesses.md): the same model asked to build a C++ and Vulkan PBR demo in an empty folder, through the bench, an omp-door tab and the coding lane. No run rendered an image; most failures were the system's and are fixed, and what remains is the model.
- [Which local model should take which turn](research/2026-12-12-routing-battery-results.md): the routing battery on the laptop, for the best pick. A 2.2B model built for sorting sorts turns far better than any general model up to 9B, small general models are no sorters, and on searches Lucy (1.7B) does as well as a general model of its speed, not better.
- [The run ledger](run-ledger.md): one row per run (a conversation turn, an agent, a research question, a job), whether it finished, and what it cost.
- [Trust, approvals and spending](trust.md): the trust dial, what reaches you as a question, and what the box may spend on cloud models.
- [Read and edit code with an editor](how-to/read-and-edit-code-with-an-editor.md): step by step, opening what a tab names in your editor and starting agents from Zed that the cockpit shows.
- [Start a new project with Pronis](how-to/start-a-new-project.md): step by step, building something of your own, as an addon or on its own, with the same rules and the local models.
- [Work on it with a coding agent](how-to/work-with-a-coding-agent.md): step by step, what an agent loads when it works on Pronis itself and where it writes.
