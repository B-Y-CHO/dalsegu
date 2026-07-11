from glob import glob
import os

from setuptools import find_packages, setup

package_name = 'dalseogu_gazebo_demo'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
        (os.path.join('share', package_name, 'models'), glob('models/*.sdf')),
        (
            os.path.join(
                'share', package_name, 'models',
                'faulty_streetlight_billboard'
            ),
            glob('models/faulty_streetlight_billboard/*.sdf')
            + glob('models/faulty_streetlight_billboard/*.config'),
        ),
        (
            os.path.join(
                'share', package_name, 'models',
                'faulty_streetlight_billboard', 'materials', 'scripts'
            ),
            glob(
                'models/faulty_streetlight_billboard/materials/scripts/*'
            ),
        ),
        (
            os.path.join(
                'share', package_name, 'models',
                'faulty_streetlight_billboard', 'materials', 'textures'
            ),
            glob(
                'models/faulty_streetlight_billboard/materials/textures/*'
            ),
        ),
        (os.path.join('share', package_name, 'worlds'), glob('worlds/*.world')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Dalseogu Demo Team',
    maintainer_email='dev@example.com',
    description='Self-contained Gazebo Classic UGV danger-zone event demo.',
    license='Apache-2.0',
    entry_points={
        'console_scripts': [
            'danger_zone_detector = '
            'dalseogu_gazebo_demo.danger_zone_detector:main',
        ],
    },
)
