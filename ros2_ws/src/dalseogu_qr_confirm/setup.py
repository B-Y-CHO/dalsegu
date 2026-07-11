from setuptools import find_packages, setup

package_name = "dalseogu_qr_confirm"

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
    description="Detects UAV escort confirmation QR codes and notifies FastAPI.",
    license="Apache-2.0",
    entry_points={
        "console_scripts": [
            "qr_confirm = dalseogu_qr_confirm.qr_confirm_node:main",
            "make_qr = dalseogu_qr_confirm.make_qr:main",
            "uav_camera_web = dalseogu_qr_confirm.uav_camera_web_node:main",
        ],
    },
)
