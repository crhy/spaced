# Skybox credits

## spaced-space.jpg

Star data: NASA/Goddard Space Flight Center Scientific Visualization
Studio, "Deep Star Maps 2020"
(https://svs.gsfc.nasa.gov/vis/a000000/a004800/a004851/starmap_2020_16k.exr,
project page https://svs.gsfc.nasa.gov/4851).

Required credit, copied from the SVS page's credits section:

> NASA/Goddard Space Flight Center Scientific Visualization Studio. Gaia DR2:
> ESA/Gaia/DPAC. Constellation figures based on those developed for the IAU
> by Alan MacRobert of *Sky and Telescope* magazine (Roger Sinnott and Rick
> Fienberg).

Rendered by `scripts/render-skybox-space.py`: the sphere is rotated so the
Carina Nebula sits at the horizon centre, a filmic tone map with a black
point lifts the dust lanes and stars, and a soft glow tinted with the
dominant colours of `roman-carina-nebula.jpg` is blended around Carina.

## Photographic skies

Rendered by `scripts/render-skybox-sky.py` from Poly Haven HDRI photographs
(https://polyhaven.com). All three assets are CC0 public domain, so no
credit is required; the lines are kept anyway.

- win7-clouds.jpg - Kloofendal 48d Partly Cloudy (Pure Sky), Poly Haven, CC0
- winxp-clouds.jpg - Table Mountain 1 (Pure Sky), Poly Haven, CC0
- win7-dark-moonlit.jpg - Kloofendal 38d Partly Cloudy (Pure Sky), Poly
  Haven, CC0, day-for-night graded with a synthetic moon and star field
The `-4k.jpg` files are the same pictures scaled to 4096x2048, for computers
without a graphics card; the `-2k.jpg` files are scaled to 2048x1024 for those
computers on a screen at most 1920 pixels wide (#652).
