# Fully reproducible: every engine and veraPDF pinned in one image so the
# comparison does not depend on what happens to be installed locally.
#
# LibreOffice roughly triples the image size. That is the price of testing what
# enterprise document pipelines actually run rather than only what is small.
FROM debian:bookworm-slim

ARG TYPST_VERSION=v0.15.1
ARG WEASYPRINT_VERSION=69.0
ARG VERAPDF_URL=https://software.verapdf.org/rel/verapdf-installer.zip

RUN apt-get update && apt-get install -y --no-install-recommends \
      curl xz-utils unzip ca-certificates python3 default-jre-headless \
      chromium fonts-liberation \
      libreoffice-writer \
      python3-pip libpango-1.0-0 libpangoft2-1.0-0 \
 && rm -rf /var/lib/apt/lists/*

# WeasyPrint is pinned via pip rather than taken from apt. Bookworm ships
# 57.2, which predates the PDF/A 'a' and 'u' variants entirely -- benchmarking
# that version would report version-specific gaps as if they were inherent to
# the engine. Everything else here is pinned, so this is too.
RUN pip3 install --no-cache-dir --break-system-packages \
      "weasyprint==${WEASYPRINT_VERSION}"

# Typst
RUN ARCH="$(dpkg --print-architecture)" \
 && case "$ARCH" in \
      amd64) T=x86_64-unknown-linux-musl ;; \
      arm64) T=aarch64-unknown-linux-musl ;; \
      *) echo "unsupported: $ARCH" && exit 1 ;; \
    esac \
 && curl -fsSL "https://github.com/typst/typst/releases/download/${TYPST_VERSION}/typst-${T}.tar.xz" -o /tmp/t.tar.xz \
 && tar -xf /tmp/t.tar.xz -C /tmp && mv /tmp/typst-${T}/typst /usr/local/bin/typst \
 && chmod +x /usr/local/bin/typst && rm -rf /tmp/t.tar.xz /tmp/typst-${T}

# veraPDF, installed headlessly via its IzPack auto-install descriptor
RUN curl -fsSL "$VERAPDF_URL" -o /tmp/v.zip && unzip -q /tmp/v.zip -d /tmp/v \
 && D="$(find /tmp/v -maxdepth 1 -type d -name 'verapdf-*')" \
 && printf '%s\n' \
      '<?xml version="1.0" encoding="UTF-8" standalone="no"?>' \
      '<AutomatedInstallation langpack="eng">' \
      '<com.izforge.izpack.panels.htmlhello.HTMLHelloPanel id="welcome"/>' \
      '<com.izforge.izpack.panels.target.TargetPanel id="install_dir"><installpath>/opt/verapdf</installpath></com.izforge.izpack.panels.target.TargetPanel>' \
      '<com.izforge.izpack.panels.packs.PacksPanel id="sdk_pack_select"><pack index="0" name="veraPDF GUI" selected="true"/><pack index="1" name="veraPDF Validation model" selected="true"/></com.izforge.izpack.panels.packs.PacksPanel>' \
      '<com.izforge.izpack.panels.install.InstallPanel id="install"/>' \
      '<com.izforge.izpack.panels.finish.FinishPanel id="finish"/>' \
      '</AutomatedInstallation>' > /tmp/auto.xml \
 && java -jar "$D"/verapdf-izpack-installer-*.jar /tmp/auto.xml \
 && ln -s /opt/verapdf/verapdf /usr/local/bin/verapdf \
 && rm -rf /tmp/v /tmp/v.zip

ENV CHROME_BIN=/usr/bin/chromium
# LibreOffice refuses to start without a writable profile directory.
ENV HOME=/tmp
WORKDIR /bench
COPY compare.py .
COPY docs/ docs/
CMD ["python3", "compare.py", "--out", "/bench/results/results.json"]
