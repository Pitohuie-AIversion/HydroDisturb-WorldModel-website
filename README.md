# HydroDisturb-WorldModel Website (FlowScope 3D)

Interactive 3D flow-field visualization and presentation website for **[HydroDisturb-WorldModel](https://github.com/Pitohuie-AIversion/HydroDisturb-WorldModel)** and **[HydroDisturb-Bench](https://github.com/Pitohuie-AIversion/HydroDisturb-Bench)**.

## FlowScope r27

Explore the seven chapters in [Chinese](https://pitohuie-aiversion.github.io/HydroDisturb-WorldModel-website/?lang=zh) or [English](https://pitohuie-aiversion.github.io/HydroDisturb-WorldModel-website/?lang=en). The first chapter plays all 60 seconds of the C04 cylinder-wake sequence in eight seconds. Chapter six lets you step through the Flow Matching update at a fixed physical time.

The 45-second film includes Chinese and English narration and subtitles. The recorded interface is in Chinese. [Watch the English film](https://pitohuie-aiversion.github.io/HydroDisturb-WorldModel-website/film.html?lang=en) · [Original Sites exhibit](https://flowscope-3d-sealien.annot-williamskwn.chatgpt.site/)

The published r27 exhibit, including its bilingual interface, data and film, is in `docs/`. GitHub Pages serves this directory directly. For an offline presentation, download the repository and run `python docs/launch.py --open` from its root. All runtime assets are included.

## Structure

- `flowscope-3d-v2/`: Vite + TypeScript + WebGL2/Three.js interactive 3D wake visualization application, data assets, scripts, and docs.

## Local Development

```bash
cd flowscope-3d-v2
npm install
npm run dev
```

## Build the Vite development project

```bash
cd flowscope-3d-v2
npm run build
```
