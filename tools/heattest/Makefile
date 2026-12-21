# Host tests for src/heat: the real firmware sources compiled natively against
# fakes of whatever sits below each seam.
#
#   make                  build and run everything
#   make vectors ACOVA=…  regenerate vectors.h from the reference encoder, in a
#                         clone of https://github.com/antoinecellerier/acova-x2d

ROOT := ../..
CXXFLAGS := -std=c++17 -g -O1 -Wall -Wextra -Werror -Wno-format-zero-length \
            -fsanitize=address,undefined -fno-sanitize-recover=all \
            -Istubs -I$(ROOT)/include -I$(ROOT)/src/heat
# Heat.cpp is the device glue: SPI, RTC memory, sleep.
HEAT_SRCS := $(filter-out %/Heat.cpp,$(wildcard $(ROOT)/src/heat/*.cpp))
TEST_SRCS := $(wildcard *.cpp)
OBJS := $(patsubst $(ROOT)/src/heat/%.cpp,build/heat_%.o,$(HEAT_SRCS)) $(TEST_SRCS:%.cpp=build/%.o)
HDRS := $(wildcard *.h stubs/*.h stubs/*/*.h $(ROOT)/src/heat/*.h)

.PHONY: all vectors clean
all: build/heattest build/replay
	./build/heattest
	python3 check_log.py build/run.bin build/run.csv build/replay
	python3 check_log.py --settings build/settings.bin build/settings.txt build/replay
	python3 check_log.py --days build/wrapped.bin build/wrapped.csv.days
	python3 check_log.py --hours build/paused.bin 0.25
	python3 check_log.py --hours build/lost.bin 2

build/heattest: $(OBJS)
	$(CXX) $(CXXFLAGS) -o $@ $^

build/replay: replay/replay.cpp build/heat_PiController.o
	$(CXX) $(CXXFLAGS) -o $@ $^

build/heat_%.o: $(ROOT)/src/heat/%.cpp $(HDRS) Makefile | build
	$(CXX) $(CXXFLAGS) -c -o $@ $<
build/%.o: %.cpp $(HDRS) Makefile | build
	$(CXX) $(CXXFLAGS) -c -o $@ $<
build:
	mkdir -p $@

# Through a temporary file: a failing generator must not leave a truncated one.
vectors:
	$(if $(ACOVA),,$(error set ACOVA to a clone of https://github.com/antoinecellerier/acova-x2d))
	python3 gen_vectors.py "$(ACOVA)" > vectors.h.tmp && mv vectors.h.tmp vectors.h

clean:
	rm -rf build
