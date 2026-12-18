cmake_minimum_required(VERSION 3.15)
project(xfoil_core Fortran)

# XFOIL 6.99 numerical core, built as a shared library for XFOIL Studio.
#
# Notes on flags:
#  * -fdefault-real-8 : XFOIL is run in double precision.
#  * No -ffpe-trap    : a diverging viscous solution must return "not
#                       converged" instead of killing the host process.
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

set(CMAKE_Fortran_FLAGS "${CMAKE_Fortran_FLAGS} -fdefault-real-8 -fPIC -std=legacy -w")
set(CMAKE_Fortran_FLAGS_RELEASE "-O2")
set(CMAKE_Fortran_FLAGS_DEBUG "-O0 -g -fbounds-check -fbacktrace")

set(XFOIL_SOURCES
  # include (state) modules
  src/i_pindex.f90 src/i_xfoil.f90 src/i_blpar.f90 src/i_circle.f90 src/i_xbl.f90
  # shared modules
  src/s_xbl.f90 src/s_xoper.f90 src/s_xfoil.f90
  # main modules
  src/m_aread.f90 src/m_iopol.f90 src/m_naca.f90 src/m_sort.f90 src/m_spline.f90
  src/m_userio.f90 src/m_xbl.f90 src/m_xblsys.f90 src/m_xfoil.f90 src/m_xgdes.f90
  src/m_xgeom.f90 src/m_xmdes.f90 src/m_xoper.f90 src/m_xpanel.f90 src/m_xpol.f90
  src/m_xqdes.f90 src/m_xsolve.f90 src/m_xutils.f90
  # C APIs
  src/api.f90 src/api_ext.f90)

add_library(xfoil SHARED ${XFOIL_SOURCES})

if(APPLE)
  # Make the library relocatable next to the Python package.
  set_target_properties(xfoil PROPERTIES INSTALL_NAME_DIR "@loader_path")
endif()
if(MINGW)
  # Bundle the GCC runtime so the DLL works without MinGW on PATH.
  target_link_options(xfoil PRIVATE -static-libgfortran -static-libgcc -static)
endif()

set(XFOIL_STUDIO_LIBDIR "${CMAKE_CURRENT_SOURCE_DIR}/../xfoil_studio/lib" CACHE PATH
    "Where the built library is copied for the Python package")
add_custom_command(TARGET xfoil POST_BUILD
  COMMAND ${CMAKE_COMMAND} -E make_directory ${XFOIL_STUDIO_LIBDIR}
  COMMAND ${CMAKE_COMMAND} -E copy $<TARGET_FILE:xfoil> ${XFOIL_STUDIO_LIBDIR}/
  COMMENT "Copying XFOIL core into the xfoil_studio package")
