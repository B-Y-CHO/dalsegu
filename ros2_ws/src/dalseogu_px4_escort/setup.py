from setuptools import find_packages, setup

package_name = "dalseogu_px4_escort"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Dalseogu Demo Team",
    maintainer_email="dev@example.com",
    description=(
        "Dispatches Android UAV escort requests from ROS 2 to PX4 over MAVLink."
    ),
    license="Apache-2.0",
    entry_points={
        "console_scripts": [
            "px4_escort = dalseogu_px4_escort.px4_escort_node:main",
        ],
    },
)
