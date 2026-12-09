# Kubernetes tutorial: canonical chapter

The full chapter is now maintained in the `coenradie_com` website repository:

`content/tutorials/kubernetes-introduction/case-management/index.md`

The visual overview lives beside it in `overview/index.md`, with its SVG
diagrams. Edit those website sources; do not maintain a second copy of the
chapter in this sample repository. This repository owns the runnable
application, manifests, tests and reproducible sample checkpoints.

To preview both chapters from the website checkout:

```bash
hugo server --buildDrafts --environment development --port 1315 \
  --destination public-tutorial-preview
```

Open <http://localhost:1315/tutorials/kubernetes-introduction/>. The section is
still a local draft and is excluded from a normal production build.

## Run the sample

From this sample checkout:

```bash
make tutorial-up
```

The frontend is at <http://localhost:8080>; the case and triage APIs are at
<http://localhost:8081/docs> and <http://localhost:8082/docs>. No Dapr runtime or
OpenAI key is required. `make tutorial-down` removes the disposable stack.

The complete choices, health-check explanation, controlled failure exercise
and Kubernetes deployment steps are in the website chapter. The checkpoint
branch `tutorial/kubernetes-baseline` currently exists locally and has not been
pushed to GitHub.
