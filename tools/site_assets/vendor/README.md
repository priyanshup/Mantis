Third-party browser libraries bundled with the Mantis site (offline use).

- turndown.js: Turndown 7.2.4, MIT licence, https://github.com/mixmark-io/turndown
- turndown-plugin-gfm.js: turndown-plugin-gfm 1.0.2, MIT licence, https://github.com/mixmark-io/turndown-plugin-gfm

Used only by the page editor (HTML back to Markdown). Loaded when Edit is clicked.

- mermaid.min.js: Mermaid 11.17.2, MIT licence (mermaid.LICENSE), https://github.com/mermaid-js/mermaid

Mermaid is used only by docs/mantis-readme.html (tools/readme_html.py), which loads it from here so the diagrams draw offline. The site does not load it.
