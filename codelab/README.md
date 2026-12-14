# Zero to real-time on QNX 8.0 with an AI agent

This nine-step tutorial was authored in December 2026 for the QNX Global Hackathon. The reference results are E01 (hello), E02 (Pilot CLI over serial) and E03 (Sensor Actor). The HTML embeds its CSS, JavaScript and evidence excerpts. It opens directly from disk and needs no external assets.

## Build and preview

From the QNX Pilot repository root:

```sh
python3 codelab/build.py
python3 -m http.server 8000 --bind 127.0.0.1 --directory codelab/docs
```

Open [the local preview](http://127.0.0.1:8000/). The first command uses the Python standard library and writes `codelab/docs/index.html`. The second is optional for previewing clipboard and link behavior over HTTP.

## Hosting

Publish the **contents of `codelab/docs/`** as the site root. A static host serves `index.html` from that root. The tutorial can also live in a subdirectory, since its navigation uses page fragments and its styling and JavaScript are inline.

For GitHub Pages, the branch-based publisher accepts the branch root or that branch's root-level `/docs`. It cannot select the nested `/codelab/docs` folder. Two layouts work:

- **Dedicated Pages branch or repository.** Put the generated `index.html` at the root of the publishing branch, then choose that branch and `/ (root)` in Pages' **Deploy from a branch** settings.
- **Existing project repository using Pages Actions.** Choose **GitHub Actions** as the Pages source. Build with `python3 codelab/build.py` and set the Pages artifact upload path to `codelab/docs`. The project's root `docs/` contains other documentation.

For either layout, publish the separate project source repository with the experiment assets and link it from the same entry as the tutorial. Once the source URL is assigned, link to it in the prerequisites in `codelab/index.md` and regenerate the HTML. Use the actual Pages URL reported by GitHub. Open it in an unauthenticated browser and follow the source link before providing the tutorial URL in the Devpost bonus field. [GitHub Pages publishing sources](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

## Evidence and maintenance

- `01-…md` through `09-…md` are the lesson sources. `requires_toolchain: true` marks steps needing SDP 8.0. Step 7 also includes a simulator route.
- A fenced `expected` block shows what to look for. An `observed` block quotes a recorded experiment. `::: checkpoint`, `::: note` and `::: details` render callouts and expandable quiz answers.
- Steps 2–4 follow `infra/smoke-hello.sh` and E01. The manual boot uses the same components and a terminal serial console. Step 5 follows the E03 repository-root build and boot. Steps 6–7 explain the E02 probe, its three distinct invocations, and the CLI-to-MCP mapping. E04 provides a separate, recorded live MCP transcript. The copyable commands are instructions. The numerical evidence is from the recorded experiments.
- Keep QNX binaries, IFS files, serial socket state, account details and private receipts outside the static site. Use redacted logs from `experiments/` when updating evidence.

## First-minute challenge and optional audio

The challenge works offline before SDK setup. The build uses a snapshot of two verbatim E06 transcript lines and the independent E02 histogram, grouping the smaller bins for the reader. In the full repository it checks the snapshot against `experiments/e06-live-cli/{transcript.txt,live.cast,evidence.json}` and `experiments/e02-pilot-serial/latency.json`, including the E06 file hashes and transcript reconstructed from the PTY events. A copy of `codelab/` alone also rebuilds the same page. The generated HTML contains the excerpts, answer feedback and links to the relevant lessons. Open an answer to read its feedback. Close it or choose a different answer to try again. JavaScript also provides a Retry button. The answers, lesson links and expanded code remain usable with JavaScript disabled.

The original instrumental loop was composed for this codelab in December 2026. Its complete score is the 16-step melody and four bass tones in `MUSIC_JS` in `build.py`. Web Audio sine oscillators synthesize each note with a quiet envelope. The 8.32-second loop uses no recordings, samples, copied tunes, network requests or tracking. Music starts only when the reader activates its button. It starts off for every page load. Activating the button again silences the loop and closes its audio context. Nothing in the lesson depends on sound.
