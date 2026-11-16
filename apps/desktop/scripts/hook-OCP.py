from PyInstaller.utils.hooks import collect_delvewheel_libs_directory

datas, binaries = collect_delvewheel_libs_directory("OCP", "cadquery_ocp_novtk.libs")
