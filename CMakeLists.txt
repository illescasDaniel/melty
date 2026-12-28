# SPDX-License-Identifier: GPL-3.0-or-later
# melty superbuild: one ExternalProject per component, in dependency order, into MELTY_PREFIX.
# Run through ./build.sh (container or --native); see docs/build.md.
#
#   cmake -S . -B <work> -G Ninja -DMELTY_PREFIX=<prefix>
#   cmake --build <work>                  # everything, then fixup (RUNPATH, qt.conf, licences, VERSION) and check
#   cmake --build <work> --target mlt     # one component (and what it depends on)
#
# Each component's work tree is keyed by a hash of its pin, its patches, its recipe below and the keys of what it
# depends on, so changing a pin, a patch or a flag rebuilds that component and everything above it, and nothing else.
cmake_minimum_required(VERSION 3.25)
project(melty NONE)
include(ExternalProject)

set(MELTY_PREFIX "${CMAKE_BINARY_DIR}/prefix" CACHE PATH "Install prefix")
set(MELTY_JOBS "" CACHE STRING "Parallel jobs (default: all CPUs)")
if(NOT MELTY_JOBS)
  cmake_host_system_information(RESULT MELTY_JOBS QUERY NUMBER_OF_LOGICAL_CORES)
endif()
set(MELTY_SANITIZE "" CACHE STRING "Test build, never released: MLT with these sanitizers (address,undefined or thread; ./build.sh --sanitize)")
set(R ${CMAKE_SOURCE_DIR})
set(P ${MELTY_PREFIX})
set(J ${MELTY_JOBS})

# ---- versions.lock --------------------------------------------------------------------------------------------
file(STRINGS ${R}/versions.lock _lock REGEX "^[a-z]")
foreach(l IN LISTS _lock)
  string(REGEX REPLACE "[ \t]+" ";" f "${l}")
  list(GET f 0 n)
  list(GET f 2 v)
  list(GET f 3 pin)
  set(PIN_${n} ${pin})
  set(VER_${n} ${v})
endforeach()
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${R}/versions.lock)

# ---- common environment and flags -----------------------------------------------------------------------------
# Generic x86-64, -O2 unless a component says otherwise (see docs/build.md: rnnoise, movit and MLT follow the Shotcut
# AppImage's flags in the first build, so the renders can be compared with v2).
set(MAP "-ffile-prefix-map=${CMAKE_BINARY_DIR}/src=/usr/src/melty")
set(CF "-O2 -pipe ${MAP}")
set(PKGCFG "${P}/lib/pkgconfig:${P}/share/pkgconfig")
set(ENV_BASE
  PATH=${P}/bin:$ENV{PATH}
  PKG_CONFIG_PATH=${PKGCFG}
  LD_LIBRARY_PATH=${P}/lib
  CMAKE_PREFIX_PATH=${P}
  SOURCE_DATE_EPOCH=$ENV{SOURCE_DATE_EPOCH})
set(E ${CMAKE_COMMAND} -E env ${ENV_BASE})
set(CMAKE_COMMON
  -G Ninja
  -DCMAKE_INSTALL_PREFIX=${P}
  -DCMAKE_INSTALL_LIBDIR=lib
  -DCMAKE_PREFIX_PATH=${P}
  -DCMAKE_FIND_USE_PACKAGE_REGISTRY=OFF
  -DCMAKE_BUILD_TYPE=Release
  "-DCMAKE_C_FLAGS_RELEASE=-O2 -DNDEBUG"
  "-DCMAKE_CXX_FLAGS_RELEASE=-O2 -DNDEBUG"
  "-DCMAKE_C_FLAGS=-pipe ${MAP}"
  "-DCMAKE_CXX_FLAGS=-pipe ${MAP}"
  -DBUILD_SHARED_LIBS=ON)
set(MESON_COMMON --prefix=${P} --libdir=lib --buildtype=release -Ddefault_library=shared -Dwrap_mode=nodownload)

# ---- the component helper -------------------------------------------------------------------------------------
# melty_component(NAME [DEPS a b ...] [IN_SOURCE] CONFIGURE ... BUILD ... INSTALL ...)
# Commands may use @SRC@ and @BLD@; they run with the common environment ($E).
set(_patch_list "")
function(melty_component name)
  cmake_parse_arguments(A "IN_SOURCE" "" "DEPS;CONFIGURE;BUILD;INSTALL" ${ARGN})
  file(GLOB patches ${R}/patches/${name}/*.patch)
  set(ph "")
  foreach(p IN LISTS patches)
    file(SHA256 ${p} h)
    string(APPEND ph "${h}")
  endforeach()
  set(dk "")
  foreach(d IN LISTS A_DEPS)
    get_property(k GLOBAL PROPERTY MELTY_KEY_${d})
    string(APPEND dk "${d}=${k};")
  endforeach()
  string(SHA256 key "${PIN_${name}}|${ph}|${A_CONFIGURE}|${A_BUILD}|${A_INSTALL}|${dk}|${CF}")
  string(SUBSTRING ${key} 0 12 key)
  set_property(GLOBAL PROPERTY MELTY_KEY_${name} ${key})
  set(top ${CMAKE_BINARY_DIR}/src/${name}-${key})
  set(src ${top}/src)
  if(A_IN_SOURCE)
    set(bld ${src})
  else()
    set(bld ${top}/build)
  endif()
  foreach(step CONFIGURE BUILD INSTALL)
    set(c "")
    foreach(a IN LISTS A_${step})
      string(REPLACE "@SRC@" "${src}" a "${a}")
      string(REPLACE "@BLD@" "${bld}" a "${a}")
      list(APPEND c "${a}")
    endforeach()
    if(c)
      set(${step} ${E} ${c})
    else()
      set(${step} ${CMAKE_COMMAND} -E true)
    endif()
  endforeach()
  ExternalProject_Add(${name}
    PREFIX ${top}
    SOURCE_DIR ${src}
    BINARY_DIR ${bld}
    STAMP_DIR ${top}/stamp
    TMP_DIR ${top}/tmp
    DOWNLOAD_COMMAND bash ${R}/scripts/prep-source.sh ${name} ${src}
    UPDATE_COMMAND ""
    CONFIGURE_COMMAND ${CONFIGURE}
    BUILD_COMMAND ${BUILD}
    INSTALL_COMMAND ${INSTALL}
    DEPENDS ${A_DEPS}
    LOG_DOWNLOAD ON LOG_CONFIGURE ON LOG_BUILD ON LOG_INSTALL ON LOG_OUTPUT_ON_FAILURE ON
    USES_TERMINAL_BUILD OFF)
  set_property(GLOBAL APPEND PROPERTY MELTY_COMPONENTS ${name})
  set_property(GLOBAL APPEND PROPERTY MELTY_COMPONENT_KEYS "${name} ${VER_${name}} ${PIN_${name}} ${key}")
endfunction()

# ---- components -----------------------------------------------------------------------------------------------
melty_component(nv-codec-headers IN_SOURCE
  BUILD make PREFIX=${P}
  INSTALL make PREFIX=${P} install)

melty_component(zlib
  CONFIGURE cmake -S @SRC@ -B @BLD@ ${CMAKE_COMMON} -DZLIB_BUILD_EXAMPLES=OFF
  BUILD cmake --build @BLD@ -j ${J}
  INSTALL cmake --install @BLD@)

melty_component(libxml2
  CONFIGURE cmake -S @SRC@ -B @BLD@ ${CMAKE_COMMON}
    -DLIBXML2_WITH_PYTHON=OFF -DLIBXML2_WITH_ICU=OFF -DLIBXML2_WITH_LZMA=OFF -DLIBXML2_WITH_ZLIB=OFF
    -DLIBXML2_WITH_ICONV=ON -DLIBXML2_WITH_HTTP=OFF -DLIBXML2_WITH_FTP=OFF -DLIBXML2_WITH_READLINE=OFF
    -DLIBXML2_WITH_HISTORY=OFF -DLIBXML2_WITH_TESTS=OFF -DLIBXML2_WITH_PROGRAMS=OFF -DLIBXML2_WITH_MODULES=OFF
  BUILD cmake --build @BLD@ -j ${J}
  INSTALL cmake --install @BLD@)

melty_component(opus
  CONFIGURE cmake -S @SRC@ -B @BLD@ ${CMAKE_COMMON}
    -DOPUS_BUILD_SHARED_LIBRARY=ON -DOPUS_BUILD_TESTING=OFF -DOPUS_BUILD_PROGRAMS=OFF -DBUILD_TESTING=OFF
  BUILD cmake --build @BLD@ -j ${J}
  INSTALL cmake --install @BLD@)

melty_component(dav1d
  CONFIGURE meson setup @BLD@ @SRC@ ${MESON_COMMON}
    -Denable_tools=false -Denable_tests=false -Denable_examples=false -Denable_docs=false
  BUILD ninja -C @BLD@ -j ${J}
  INSTALL ninja -C @BLD@ install)

# SVT-AV1: libsvtav1, for HDR10 (PQ) files with the metadata in the AV1 stream (pymlt-gpu --youtube). Library only.
# -O3 and LTO are its own defaults; EXCLUDE_HASH: reproducible build. SIMD with run-time CPU dispatch.
melty_component(svt-av1
  CONFIGURE cmake -S @SRC@ -B @BLD@ ${CMAKE_COMMON} "-DCMAKE_C_FLAGS_RELEASE=-O3 -DNDEBUG"
    "-DCMAKE_CXX_FLAGS_RELEASE=-O3 -DNDEBUG" -DBUILD_APPS=OFF -DBUILD_TESTING=OFF -DEXCLUDE_HASH=ON
  BUILD cmake --build @BLD@ -j ${J}
  INSTALL cmake --install @BLD@)

# zimg: zscale for pymlt-gpu's verify helpers (compare, to709). WTFPL. SIMD with run-time CPU dispatch.
melty_component(zimg IN_SOURCE
  CONFIGURE sh -c "autoreconf -fi && ./configure --prefix=${P} --libdir=${P}/lib --enable-shared --disable-static CFLAGS='${CF}' CXXFLAGS='${CF}'"
  BUILD make -j ${J}
  INSTALL make install)

# freetype, harfbuzz, fontconfig: FFmpeg's drawtext (pymlt-gpu compare labels), and Qt's text. freetype first without harfbuzz,
# then harfbuzz on it. fontconfig reads the HOST's configuration and fonts (/etc/fonts; cache in /var/cache/fontconfig
# or ~/.cache/fontconfig), like any program there; its XML backend is our libxml2. It is installed through a DESTDIR
# stage, because its install also writes /etc/fonts and /var/cache, which are not ours.
# Colour emoji are pictures in PNG: freetype gets Qt's libpng, static and hidden (scripts/freetype-png.sh; its hash and
# Qt's pin are in the command, so a change of them builds freetype again). Its .pc must not ask for a libpng.
file(SHA256 ${R}/scripts/freetype-png.sh FTPNG)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${R}/scripts/freetype-png.sh)
melty_component(freetype DEPS zlib
  CONFIGURE bash ${R}/scripts/freetype-png.sh @BLD@/_png ${P} "${CF}" ${PIN_qtbase}-${FTPNG}
    meson setup @BLD@ @SRC@ ${MESON_COMMON} -Dharfbuzz=disabled -Dpng=enabled -Dbzip2=disabled
    -Dbrotli=disabled -Dzlib=system -Dtests=disabled
  BUILD ninja -C @BLD@ -j ${J}
  INSTALL sh -c "ninja -C @BLD@ install && sed -i -E 's/,? *libpng[^,]*//' ${P}/lib/pkgconfig/freetype2.pc")

melty_component(harfbuzz DEPS freetype
  CONFIGURE meson setup @BLD@ @SRC@ ${MESON_COMMON} -Dfreetype=enabled -Dglib=disabled -Dgobject=disabled
    -Dcairo=disabled -Dchafa=disabled -Dicu=disabled -Dgraphite=disabled -Dgraphite2=disabled -Dtests=disabled
    -Ddocs=disabled -Dintrospection=disabled -Dutilities=disabled -Dbenchmark=disabled -Dsubset=disabled
    -Draster=disabled -Dvector=disabled -Dgpu=disabled -Dpng=disabled -Dzlib=disabled
  BUILD ninja -C @BLD@ -j ${J}
  INSTALL ninja -C @BLD@ install)

melty_component(fontconfig IN_SOURCE DEPS freetype libxml2
  CONFIGURE sh -c "NOCONFIGURE=1 ./autogen.sh && ./configure --prefix=${P} --libdir=${P}/lib --sysconfdir=/etc --localstatedir=/var --enable-shared --disable-static --enable-libxml2 --disable-docs --disable-nls --disable-cache-build --disable-iconv CFLAGS='${CF}'"
  BUILD make -j ${J}
  INSTALL sh -c "make install DESTDIR=@SRC@/_stage && cp -a @SRC@/_stage${P}/. ${P}/")

# FFmpeg: LGPL-2.1+ (no --enable-gpl/version3/nonfree). --disable-autodetect, so nothing is picked up from the
# build host by accident; everything we use is enabled by name. --disable-debug --disable-stripping: no DWARF, but
# the symbol tables stay, so perf names the functions inside FFmpeg (same code, a few MB larger).
melty_component(ffmpeg DEPS nv-codec-headers zlib opus dav1d svt-av1 zimg freetype harfbuzz fontconfig
  CONFIGURE @SRC@/configure --prefix=${P} --libdir=${P}/lib --shlibdir=${P}/lib
    --enable-shared --disable-static --disable-doc --disable-ffplay --disable-debug --disable-stripping
    --disable-autodetect --enable-pthreads --enable-runtime-cpudetect --enable-x86asm
    --enable-zlib --enable-libopus --enable-libdav1d --enable-libsvtav1 --enable-libzimg
    --enable-libfreetype --enable-libharfbuzz --enable-libfontconfig
    --enable-ffnvcodec --enable-cuda --enable-nvenc --enable-nvdec --enable-cuvid
    "--extra-cflags=-I${P}/include ${MAP}" "--extra-ldflags=-L${P}/lib"
    --pkg-config=pkg-config
  BUILD make -j ${J}
  INSTALL make install)

melty_component(libepoxy
  CONFIGURE meson setup @BLD@ @SRC@ ${MESON_COMMON} -Dtests=false -Ddocs=false -Dglx=yes -Degl=yes -Dx11=true
  BUILD ninja -C @BLD@ -j ${J}
  INSTALL ninja -C @BLD@ install)

melty_component(eigen
  CONFIGURE cmake -S @SRC@ -B @BLD@ ${CMAKE_COMMON} -DBUILD_TESTING=OFF -DEIGEN_BUILD_DOC=OFF
    -DEIGEN_BUILD_PKGCONFIG=ON -DCMAKE_DISABLE_FIND_PACKAGE_Qt5=ON -DCMAKE_DISABLE_FIND_PACKAGE_BLAS=ON
  BUILD cmake --build @BLD@
  INSTALL cmake --install @BLD@)

melty_component(fftw
  CONFIGURE @SRC@/configure --prefix=${P} --libdir=${P}/lib --enable-shared --disable-static --enable-threads
    --enable-sse2 --enable-avx --enable-avx2 --disable-fortran "CFLAGS=${CF}"
  BUILD make -j ${J}
  INSTALL make install)

# movit: the Shotcut AppImage builds it with CXXFLAGS=-DNDEBUG and only libmovit.la (no tests, no demo, no SDL2).
melty_component(movit IN_SOURCE DEPS libepoxy eigen fftw
  CONFIGURE sh -c "aclocal && libtoolize --install --copy && autoconf && ./configure --prefix=${P} --libdir=${P}/lib CXXFLAGS='-O2 -DNDEBUG ${MAP}' CFLAGS='-O2 -DNDEBUG ${MAP}'"
  BUILD make -j ${J} libmovit.la
  INSTALL make install)

# Qt: qtbase + qtsvg only. Desktop OpenGL through xcb/GLX (movit needs a desktop GL context: on Wayland/GLES its
# resample shader fails on NVIDIA). Bundled harfbuzz/png/jpeg/pcre2/double-conversion/md4c/libb2, our zlib, freetype
# and fontconfig (Qt takes it only with a freetype from outside), so text in SVG files gets the host's fonts.
# No dbus/glib/icu/network/sql/printing, so the prefix asks the host only for X11/xcb and glvnd.
melty_component(qtbase DEPS zlib freetype fontconfig
  CONFIGURE cmake -S @SRC@ -B @BLD@ ${CMAKE_COMMON}
    -DQT_BUILD_EXAMPLES=OFF -DQT_BUILD_TESTS=OFF -DQT_BUILD_BENCHMARKS=OFF -DQT_GENERATE_SBOM=OFF
    -DFEATURE_relocatable=ON -DFEATURE_rpath=ON
    -DINSTALL_INCLUDEDIR=include/qt6 -DINSTALL_ARCHDATADIR=lib/qt6 -DINSTALL_PLUGINSDIR=lib/qt6/plugins
    -DINSTALL_LIBEXECDIR=lib/qt6/libexec -DINSTALL_MKSPECSDIR=lib/qt6/mkspecs -DINSTALL_QMLDIR=lib/qt6/qml
    -DINSTALL_DATADIR=share/qt6 -DINSTALL_DOCDIR=share/doc/qt6 -DINSTALL_TRANSLATIONSDIR=share/qt6/translations
    -DINSTALL_SYSCONFDIR=etc/xdg -DINSTALL_EXAMPLESDIR=share/qt6/examples -DINSTALL_TESTSDIR=share/qt6/tests
    -DINPUT_opengl=desktop -DFEATURE_opengl=ON -DFEATURE_egl=ON -DFEATURE_xcb=ON -DFEATURE_xcb_xlib=ON
    -DFEATURE_xlib=ON -DFEATURE_xkbcommon=ON -DFEATURE_xcb_glx_plugin=ON -DFEATURE_xcb_egl_plugin=ON
    -DFEATURE_vulkan=OFF -DFEATURE_eglfs=OFF -DFEATURE_linuxfb=OFF -DFEATURE_vnc=OFF
    -DFEATURE_gbm=OFF -DFEATURE_kms=OFF -DFEATURE_drm_atomic=OFF
    -DFEATURE_dbus=OFF -DFEATURE_glib=OFF -DFEATURE_icu=OFF -DFEATURE_fontconfig=ON
    -DFEATURE_libudev=OFF -DFEATURE_evdev=OFF -DFEATURE_libinput=OFF -DFEATURE_tslib=OFF
    -DFEATURE_mtdev=OFF -DFEATURE_sessionmanager=OFF -DFEATURE_gtk3=OFF -DFEATURE_zstd=OFF
    -DFEATURE_openssl=OFF -DFEATURE_gssapi=OFF -DFEATURE_libproxy=OFF -DFEATURE_brotli=OFF
    -DFEATURE_journald=OFF -DFEATURE_syslog=OFF -DFEATURE_slog2=OFF -DFEATURE_lttng=OFF
    -DFEATURE_backtrace=OFF -DFEATURE_cups=OFF -DFEATURE_printsupport=OFF
    -DFEATURE_sql=OFF -DFEATURE_network=OFF -DFEATURE_testlib=OFF -DFEATURE_accessibility_atspi_bridge=OFF
    -DFEATURE_system_zlib=ON -DFEATURE_system_png=OFF -DFEATURE_system_jpeg=OFF
    -DFEATURE_system_freetype=ON -DFEATURE_system_harfbuzz=OFF -DFEATURE_system_pcre2=OFF
    -DFEATURE_system_doubleconversion=OFF -DFEATURE_system_md4c=OFF -DFEATURE_system_libb2=OFF
    -DFEATURE_freetype=ON -DFEATURE_harfbuzz=ON -DFEATURE_png=ON -DFEATURE_jpeg=ON
    -DFEATURE_gif=OFF -DFEATURE_ico=OFF -DFEATURE_sql_sqlite=OFF -DFEATURE_system_sqlite=OFF
    -DFEATURE_xcb_sm=OFF
  BUILD cmake --build @BLD@ -j ${J}
  INSTALL cmake --install @BLD@)

melty_component(qtsvg DEPS qtbase
  CONFIGURE cmake -S @SRC@ -B @BLD@ ${CMAKE_COMMON} -DQT_BUILD_EXAMPLES=OFF -DQT_BUILD_TESTS=OFF
    -DQT_GENERATE_SBOM=OFF
  BUILD cmake --build @BLD@ -j ${J}
  INSTALL cmake --install @BLD@)

# rnnoise: Shotcut's flags (CFLAGS=-DNDEBUG, --enable-x86-rtcd) so audio.wav can match v2 bit for bit.
melty_component(rnnoise IN_SOURCE
  CONFIGURE sh -c "./autogen.sh && ./configure --prefix=${P} --libdir=${P}/lib --enable-shared --disable-static --enable-x86-rtcd --disable-examples --disable-doc CFLAGS='-O2 -ffp-contract=off -DNDEBUG ${MAP}'"
  BUILD make -j ${J}
  INSTALL make install)

# Rubber Band: keeps the pitch of sound that plays faster or slower (MLT's rbpitch, used by timewarp). Its own FFT and
# resampler, so it needs nothing else.
melty_component(rubberband
  CONFIGURE meson setup @BLD@ @SRC@ ${MESON_COMMON} -Dfft=builtin -Dresampler=builtin -Djni=disabled -Dladspa=disabled
    -Dlv2=disabled -Dvamp=disabled -Dcmdline=disabled -Dtests=disabled
  BUILD ninja -C @BLD@ -j ${J}
  INSTALL ninja -C @BLD@ install)

# MLT: only the 8 modules a render needs (docs/inventory.md §2), and rubberband for clips at another speed. GPL on, GPL3 off, RELOCATABLE (modules, data and
# movit shaders are found from bin/melt's location). Release (-O3), as Shotcut builds it.
set(MLT_MODS_OFF DECKLINK FREI0R GDK GLAXNIMATE_QT6 JACKRACK KDENLIVE NDI OLDFILM OPENCV OPENFX PLACEBO PLUS PLUSGPL
  RESAMPLE RTAUDIO SDL1 SDL2 SOX SPATIALAUDIO VIDSTAB VORBIS)
set(MLT_OFF "")
foreach(m IN LISTS MLT_MODS_OFF)
  list(APPEND MLT_OFF -DMOD_${m}=OFF)
endforeach()
set(MLT_REL "-O3 -DNDEBUG")
set(MLT_SAN "")
if(MELTY_SANITIZE)
  # USE_MLT_POOL=0: plain allocations, so the sanitizer sees every frame buffer (MLT's pool recycles them).
  set(MLT_REL "-O1 -g -DNDEBUG -fno-omit-frame-pointer -fsanitize=${MELTY_SANITIZE} -DUSE_MLT_POOL=0")
  foreach(k EXE SHARED MODULE)
    list(APPEND MLT_SAN "-DCMAKE_${k}_LINKER_FLAGS=-fsanitize=${MELTY_SANITIZE}")
  endforeach()
endif()
melty_component(mlt DEPS ffmpeg libxml2 movit qtbase qtsvg rnnoise rubberband fftw
  CONFIGURE cmake -S @SRC@ -B @BLD@ ${CMAKE_COMMON}
    "-DCMAKE_C_FLAGS_RELEASE=${MLT_REL}" "-DCMAKE_CXX_FLAGS_RELEASE=${MLT_REL}" ${MLT_SAN}
    -DGPL=ON -DGPL3=OFF -DRELOCATABLE=ON -DBUILD_TESTING=OFF -DBUILD_DOCS=OFF -DCLANG_FORMAT=OFF
    -DBUILD_TESTS_WITH_QT6=OFF -DUSE_LADSPA=OFF -DUSE_LV2=OFF -DUSE_VST2=OFF -DUSE_AVDEVICE=ON
    -DMOD_AVFORMAT=ON -DMOD_MOVIT=ON -DMOD_QT6=ON -DMOD_RNNOISE=ON -DMOD_XML=ON -DMOD_NORMALIZE=ON -DMOD_XINE=ON
    -DMOD_RUBBERBAND=ON
    ${MLT_OFF} -DCMAKE_DISABLE_FIND_PACKAGE_SDL2=ON
  BUILD cmake --build @BLD@ -j ${J}
  INSTALL cmake --install @BLD@)

# ---- fixup and check ------------------------------------------------------------------------------------------
get_property(ALL GLOBAL PROPERTY MELTY_COMPONENTS)
get_property(KEYS GLOBAL PROPERTY MELTY_COMPONENT_KEYS)
string(REPLACE ";" "\n" KEYS_TXT "${KEYS}")
file(WRITE ${CMAKE_BINARY_DIR}/component-keys.txt "${KEYS_TXT}\n")
add_custom_target(fixup ALL
  COMMAND ${E} bash ${R}/scripts/fixup-prefix.sh ${P} ${CMAKE_BINARY_DIR}
  COMMENT "fixup: RUNPATH, qt.conf, licences, VERSION"
  VERBATIM)
add_custom_target(check ALL
  COMMAND ${CMAKE_COMMAND} -E env MELTY_SANITIZE=${MELTY_SANITIZE} bash ${R}/scripts/check-prefix.sh ${P} ${CMAKE_BINARY_DIR}/ldd-report-container.txt
  VERBATIM)
add_dependencies(fixup ${ALL})
add_dependencies(check fixup)
