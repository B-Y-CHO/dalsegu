from setuptools import find_packages, setup

package_name = "dalseogu_event_bridge"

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
        "Forwards JSON robot events from ROS 2 to the Dalseogu FastAPI server."
    ),
    license="Apache-2.0",
    entry_points={
        "console_scripts": [
            "event_bridge = dalseogu_event_bridge.event_bridge_node:main",
        ],
    },
)
