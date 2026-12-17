FROM python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
RUN apt-get update -qq && apt-get install -y --no-install-recommends default-jre-headless aapt apksigner android-framework-res libsmali-java zipalign && rm -rf /var/lib/apt/lists/*
RUN ls /usr/share/java/*smali* && dpkg -L android-framework-res | grep apk
WORKDIR /work
USER 65534:65534
