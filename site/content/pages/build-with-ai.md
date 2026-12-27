# Build with AI

Use Teloce's published Markdown as the source of truth when working with a
coding agent. The site does not send your prompts or source code to a server.

## Point an agent at the reference

Start from [`llms.txt`](../../llms.txt) for the page index or
[`llms-full.txt`](../../llms-full.txt) for the combined published documentation.
Individual pages are available as raw Markdown through the documentation
navigation's **View Markdown** link.

For repository changes, ask the agent to read the root
[`AGENTS.md`](https://github.com/aldanedev-create/teloce-py/blob/main/AGENTS.md)
and the relevant guide before editing. For example:

> Read the Teloce-Py agent instructions and the documentation for the feature
> I am changing. Compare claims with the source, write a failing regression
> test, make a focused change, and run the narrow tests followed by the relevant
> full checks. Do not invent APIs or edit generated build output.

## Keep the sources aligned

- `docs/` is the repository's main reference documentation.
- `docs/lessons/` contains the numbered learning path.
- `src/teloce/ai/` contains guidance distributed to generated projects.
- `llms.txt`, `llms-full.txt`, the published site pages, and search data are
  generated from repository content.

Do not send secrets or private application data to an AI tool. Verify generated
code, especially code that handles authentication, authorization, user input,
and HTML output.
