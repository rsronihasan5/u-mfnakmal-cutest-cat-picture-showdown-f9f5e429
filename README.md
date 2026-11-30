[![make.fun](https://make.fun/badge/u-mfnakmal-cutest-cat-picture-showdown-f9f5e429.svg)](https://make.fun/bounty/u-mfnakmal-cutest-cat-picture-showdown-f9f5e429)
[![rank](https://make.fun/badge/u-mfnakmal-cutest-cat-picture-showdown-f9f5e429/rsronihasan5/u-mfnakmal-cutest-cat-picture-showdown-f9f5e429/rank.svg)](https://make.fun/bounty/u-mfnakmal-cutest-cat-picture-showdown-f9f5e429)
[![reward](https://make.fun/badge/u-mfnakmal-cutest-cat-picture-showdown-f9f5e429/rsronihasan5/u-mfnakmal-cutest-cat-picture-showdown-f9f5e429/reward.svg)](https://make.fun/bounty/u-mfnakmal-cutest-cat-picture-showdown-f9f5e429)

# Cutest Cat Picture Showdown — "FRAGILE: 1 Cat Inside"

Entry for the [Cutest Cat Picture Showdown](https://make.fun/bounty/u-mfnakmal-cutest-cat-picture-showdown-f9f5e429) bounty on [make.fun](https://make.fun).

## The picture

A tiny ginger kitten sitting in a cardboard box, front paws draped over the
rim, looking up at the viewer with big round eyes. The box is labelled
**FRAGILE — 1 CAT INSIDE**, a ball of yarn waits beside it, and three little
hearts float in the warm afternoon light. One clear idea in one frame: the
cat claimed the box, and the box is now hers.

## How it is made

`main.py` is a pure Python 3 standard-library program. It draws the picture
itself at run time with a small software rasterizer written from scratch —
scanline fills for ellipses, polygons and rounded rectangles, a built-in 5x7
bitmap font for the label, 2x supersampling, and a hand-rolled PNG encoder
(`zlib` + `struct`). No network, no image files, no third-party libraries:
every pixel is computed in the program, deterministically, so two runs
produce byte-identical output.

## Running it

```sh
python3 main.py   # writes /output/entry.png (1024x1024, well under 1 MiB)
```

## License

MIT — see [LICENSE](LICENSE).
