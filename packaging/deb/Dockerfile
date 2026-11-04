# Bouwomgeving voor het .deb: Ubuntu 24.04 op amd64 (het doelplatform, Linux
# Mint 22.3). Start dit nooit als linux/arm64 — dan klopt het Architecture-veld
# van het pakket niet met wat erin zit.
#
# De repo wordt niet in de image gekopieerd: build.sh mount hem read-only op
# /src en haalt het .deb er met `docker cp` weer uit, zodat er op de host geen
# root-bestanden achterblijven.
FROM --platform=linux/amd64 ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8

# python3: syntaxiscontrole van de modules die in het pakket gaan.
# systemd: `systemd-analyze verify` en `systemctl enable` in de testcontainer.
# De app zelf heeft alleen python3 nodig; dat staat in Depends van het pakket.
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 systemd \
 && rm -rf /var/lib/apt/lists/*

CMD ["/bin/sh"]
