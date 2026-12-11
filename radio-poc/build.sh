#!/bin/sh
# SPDX-FileCopyrightText: 2026 Bhaskar Krishnamachari, ANRG USC
# SPDX-License-Identifier: BSD-3-Clause

set -eu
: "${NS3_ROOT:?Set NS3_ROOT to the unpacked ns3 wheel's ns3 directory}"
lib="$NS3_ROOT/lib64"
c++ -std=c++20 -O2 -I"$NS3_ROOT/include" radio.cc -L"$lib" -Wl,-rpath,"$lib" -Wl,-rpath-link,"$lib" \
  -lns3.44-wifi -lns3.44-propagation -lns3.44-mobility -lns3.44-network -lns3.44-core -o radio
