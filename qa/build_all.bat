@echo off
setlocal EnableExtensions EnableDelayedExpansion

for %%I in ("%~dp0..") do set "REPO_ROOT=%%~fI"
cd /d "%REPO_ROOT%"

if exist "%REPO_ROOT%\swarm.env" (
  for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%REPO_ROOT%\swarm.env") do (
    call :load_env_pair "%%~A" "%%~B"
  )
)

where cl >nul 2>&1
if errorlevel 1 (
  if defined VS_VCVARS (
    if exist "!VS_VCVARS!" call "!VS_VCVARS!" >nul
  )
)
where cl >nul 2>&1
if errorlevel 1 (
  set "VSWHERE="
  if exist "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" (
    set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
  ) else if exist "%ProgramFiles%\Microsoft Visual Studio\Installer\vswhere.exe" (
    set "VSWHERE=%ProgramFiles%\Microsoft Visual Studio\Installer\vswhere.exe"
  )
  if defined VSWHERE (
    for /f "usebackq delims=" %%I in (`"!VSWHERE!" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do (
      if exist "%%I\VC\Auxiliary\Build\vcvars64.bat" set "VS_VCVARS=%%I\VC\Auxiliary\Build\vcvars64.bat"
    )
    if defined VS_VCVARS if exist "!VS_VCVARS!" call "!VS_VCVARS!" >nul
  )
)
where cl >nul 2>&1
if errorlevel 1 (
  echo [ERROR] MSVC compiler ^(cl.exe / vcvars64.bat^) not found.
  echo         Run from a Developer Command Prompt or configure swarm.env:
  echo           python scripts\env_setup.py init --write-presets
  exit /b 1
)

if not defined VCPKG_ROOT (
  for /f "delims=" %%V in ('where vcpkg 2^>nul') do (
    if not defined VCPKG_ROOT if exist "%%~dpVscripts\buildsystems\vcpkg.cmake" set "VCPKG_ROOT=%%~dpV"
  )
)
if not defined VCPKG_ROOT (
  if exist "%USERPROFILE%\vcpkg\scripts\buildsystems\vcpkg.cmake" set "VCPKG_ROOT=%USERPROFILE%\vcpkg"
)
if not defined VCPKG_ROOT (
  echo [ERROR] VCPKG_ROOT not found ^(scripts\buildsystems\vcpkg.cmake missing^).
  echo         Configure local paths via interactive auto-detect setup:
  echo           python scripts\env_setup.py init --write-presets
  exit /b 1
)

set "PREFIX_LIST="
for %%V in (SWARM_ZENOH_PREFIX SWARM_MCAP_PREFIX SWARM_CYCLONEDDS_PREFIX SWARM_CMAKE_PREFIX_PATH CMAKE_PREFIX_PATH) do (
  call :append_prefix "%%V"
)

for %%P in (msvc-debug msvc-release) do (
  call :build_preset %%P || exit /b 1
)
echo === ALL DONE
exit /b 0

:build_preset
set "PRESET=%~1"
echo === configure %PRESET%
if defined PREFIX_LIST (
  if defined VCPKG_BUILDTREES_ROOT (
    cmake --preset %PRESET% "-DVCPKG_INSTALL_OPTIONS=--x-buildtrees-root=!VCPKG_BUILDTREES_ROOT!" "-DCMAKE_PREFIX_PATH=!PREFIX_LIST!" || exit /b 1
  ) else (
    cmake --preset %PRESET% "-DCMAKE_PREFIX_PATH=!PREFIX_LIST!" || exit /b 1
  )
) else (
  if defined VCPKG_BUILDTREES_ROOT (
    cmake --preset %PRESET% "-DVCPKG_INSTALL_OPTIONS=--x-buildtrees-root=!VCPKG_BUILDTREES_ROOT!" || exit /b 1
  ) else (
    cmake --preset %PRESET% || exit /b 1
  )
)
echo === build %PRESET%
cmake --build --preset %PRESET% || exit /b 1
exit /b 0

:load_env_pair
set "K=%~1"
set "V=%~2"
if not defined K exit /b 0
for /f "tokens=*" %%T in ("!K!") do set "K=%%T"
if /i "!K:~0,7!"=="export " set "K=!K:~7!"
for /f "tokens=*" %%T in ("!K!") do set "K=%%T"
if not defined K exit /b 0
if not defined V exit /b 0
if "!V:~0,1!"=="'" if "!V:~-1!"=="'" set "V=!V:~1,-1!"
if not defined !K! set "!K!=!V!"
exit /b 0

:append_prefix
set "VARNAME=%~1"
set "VAL=!%VARNAME%!"
if not defined VAL exit /b 0
if defined PREFIX_LIST (
  set "PREFIX_LIST=!PREFIX_LIST!;!VAL!"
) else (
  set "PREFIX_LIST=!VAL!"
)
exit /b 0
