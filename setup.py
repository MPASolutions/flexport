import os
import re
import sys

from setuptools import find_packages
from pip._internal.req import parse_requirements

try:
    from setuptools import setup
except ImportError:
    from distutils.core import setup


readme = open('README.rst').read()
changelog = open('CHANGELOG.rst').read().replace('.. :changelog:', '')

# allow setup.py to be run from any path
os.chdir(os.path.normpath(os.path.join(os.path.abspath(__file__), os.pardir)))

setup(
    name='flexport',
    version='24.3.1',
    packages=find_packages(),
    include_package_data=True,
    license='GNU GPLv3 License',
    description='',
    long_description=readme,
    url='',  # GitHub url
    author='MPA Solutions',
    author_email='info@mpasol.it',
    install_requires=[i.requirement for i in parse_requirements('requirements.txt', session=False)],
    classifiers=[
        'Environment :: Web Environment',
        'Framework :: Django',
        'Framework :: Django :: 1.11',
        'Intended Audience :: Developers',
        'License :: OSI Approved :: BSD License',  # example license
        'Operating System :: OS Independent',
        'Programming Language :: Python',
        'Programming Language :: Python :: 2.7',
        'Topic :: Internet :: WWW/HTTP',
        'Topic :: Internet :: WWW/HTTP :: Dynamic Content',
    ],
)
