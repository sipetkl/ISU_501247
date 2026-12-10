cmake_minimum_required(VERSION 3.8)
project(my_best_robot_simulation_setup)

find_package(ament_cmake REQUIRED)

install(DIRECTORY config launch urdf worlds meshes
  DESTINATION share/${PROJECT_NAME})
install(PROGRAMS scripts/cone_controller.py
  DESTINATION lib/${PROJECT_NAME}
  RENAME cone_controller)

ament_package()
