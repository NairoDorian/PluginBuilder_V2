# TDDeploy.cmake — POST_BUILD deploy step used by td_add_plugin() for standalone (non-PluginBuilder) builds.
#
#   cmake -DSRC=<built dll> -DDST_DIR=<__Plugins__/Name> -P TDDeploy.cmake
#
# Uses the rename-in-place trick: a DLL that TouchDesigner has loaded cannot be overwritten, but it CAN be
# renamed. So <Name>.dll is renamed to <Name>.dll.old (or .old1 .. .old50 if earlier backups are still
# mapped by TouchDesigner, mirroring PluginBuilderCore._free_old_slot), then the new build is copied into
# place. TouchDesigner picks the new file up on its next re-init of the plugin.
#
# Standalone only: when PLUGINBUILDER_BUILD=1 is in the environment (set by PluginBuilderExt /
# dev/ci.py), TDPlugin.cmake omits this POST_BUILD command and PluginBuilder itself deploys via
# PluginBuilderCore.safe_replace_file (same algorithm, plus a SHA-256 "unchanged" gate).
# Invoked from TDPlugin.cmake td_add_plugin() and td_plugin_add_runtime_dll(); the sibling repo
# ../Plugin_FFT consumes this path when built from Visual Studio / the command line without PluginBuilder.

if(NOT SRC OR NOT DST_DIR)
    message(FATAL_ERROR "TDDeploy.cmake: SRC and DST_DIR are required")
endif()

if(NOT EXISTS "${SRC}")
    message(FATAL_ERROR "TDDeploy.cmake: source file does not exist: ${SRC}")
endif()

get_filename_component(_name "${SRC}" NAME)
set(_dst "${DST_DIR}/${_name}")

file(MAKE_DIRECTORY "${DST_DIR}")

# Best-effort cleanup of any unlocked .old / .old<N> leftovers from previous swaps.
file(GLOB _old_files "${_dst}.old*")
foreach(_f IN LISTS _old_files)
    file(REMOVE "${_f}")   # silently ignored if still mapped by TouchDesigner
endforeach()

if(EXISTS "${_dst}")
    # Skip the swap entirely when bytes are identical — avoids churning the loader
    # for a no-op rebuild (mirrors safe_replace_file's 'unchanged' short-circuit).
    file(SHA256 "${_dst}" _cur)
    file(SHA256 "${SRC}" _new)
    if(_cur STREQUAL _new)
        message(STATUS "Deploy: ${_name} unchanged")
        return()
    endif()

    # Find the first free backup slot (.old, .old1 .. .old50), removing unlocked files as we go.
    set(_slot "")
    foreach(_i RANGE 0 50)
        if(_i EQUAL 0)
            set(_cand "${_dst}.old")
        else()
            set(_cand "${_dst}.old${_i}")
        endif()
        if(EXISTS "${_cand}")
            file(REMOVE "${_cand}")
        endif()
        if(NOT EXISTS "${_cand}")
            set(_slot "${_cand}")
            break()
        endif()
    endforeach()
    if(NOT _slot)
        message(FATAL_ERROR "TDDeploy.cmake: no free .old slot next to ${_dst} (51 previous versions still mapped)")
    endif()
    file(RENAME "${_dst}" "${_slot}")
endif()

file(COPY "${SRC}" DESTINATION "${DST_DIR}")
message(STATUS "Deploy: ${_name} -> ${DST_DIR}")
