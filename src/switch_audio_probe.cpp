// SPDX-License-Identifier: GPL-3.0-or-later
#include "switch_audio_probe.h"
#include "switch_audio_probe_ring.h"

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <thread>

#include <arpa/inet.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <unistd.h>
#include <switch.h>

#include <rex/cvar.h>
#include <rex/logging.h>

REXCVAR_DEFINE_STRING(gh3_audio_probe_host, "", "GH3",
                      "Optional local IPv4 receiver for experimental audio observation");
REXCVAR_DEFINE_UINT32(gh3_audio_probe_port, 28775, "GH3",
                      "UDP port for experimental audio observation");

REXCVAR_DEFINE_UINT32(gh3_thermal_probe_port, 0, "GH3",
                      "Optional local UDP receiver for existing Switch profiler temperature samples");

namespace gh3::audio_probe {
namespace {
Queue<64> queue;
std::atomic<bool> running{false};
std::atomic<bool> enabled{false};
std::atomic<uint32_t> sent{0};
std::atomic<uint32_t> send_errors{0};
std::thread worker;
int socket_fd = -1;
sockaddr_in destination{};
std::atomic<uint32_t> thermal_sample{0};
struct ThermalPacket {
  uint64_t tick_ns;
  uint32_t magic;
  uint32_t temperatures;
};
static_assert(sizeof(ThermalPacket) == 16);
}  // namespace

void Initialize() {
  if (running.load(std::memory_order_acquire)) return;
  const auto host = REXCVAR_GET(gh3_audio_probe_host);
  if (host.empty()) return;
  const uint32_t port = REXCVAR_GET(gh3_audio_probe_port);
  if (!port || port > 65535 || inet_pton(AF_INET, host.c_str(), &destination.sin_addr) != 1) {
    REXLOG_WARN("[gh3] audio probe: invalid IPv4 address or port");
    return;
  }
  destination.sin_family = AF_INET;
  destination.sin_port = htons(uint16_t(port));
  if (R_FAILED(socketInitializeDefault())) {
    REXLOG_WARN("[gh3] audio probe: socket initialization failed");
    return;
  }
  socket_fd = socket(AF_INET, SOCK_DGRAM, 0);
  const int flags = socket_fd >= 0 ? fcntl(socket_fd, F_GETFL) : -1;
  if (socket_fd < 0 || flags < 0 || fcntl(socket_fd, F_SETFL, flags | O_NONBLOCK) < 0) {
    if (socket_fd >= 0) close(socket_fd);
    socket_fd = -1;
    socketExit();
    REXLOG_WARN("[gh3] audio probe: nonblocking socket creation failed");
    return;
  }
  running.store(true, std::memory_order_release);
  const uint32_t thermal_port = REXCVAR_GET(gh3_thermal_probe_port);
  worker = std::thread([thermal_port] {
    sockaddr_in thermal_destination = destination;
    thermal_destination.sin_port = htons(uint16_t(thermal_port));
    uint32_t last_thermal = 0;
    svcSetThreadPriority(CUR_THREAD_HANDLE, 0x3F);
    Packet packet;
    while (running.load(std::memory_order_acquire)) {
      while (queue.Pop(packet)) {
        const size_t bytes = offsetof(Packet, sample) + packet.count * sizeof(int16_t);
        const auto result = sendto(socket_fd, &packet, bytes, 0,
                                   reinterpret_cast<const sockaddr*>(&destination),
                                   sizeof(destination));
        (result == static_cast<ssize_t>(bytes) ? sent : send_errors)
            .fetch_add(1, std::memory_order_relaxed);
      }
      if (thermal_port && thermal_port <= 65535) {
        const uint32_t sample = thermal_sample.load(std::memory_order_relaxed);
        if (sample && sample != last_thermal) {
          const ThermalPacket thermal{armTicksToNs(armGetSystemTick()), 0x4754484D, sample};
          if (sendto(socket_fd, &thermal, sizeof(thermal), 0,
                     reinterpret_cast<const sockaddr*>(&thermal_destination),
                     sizeof(thermal_destination)) == sizeof(thermal)) {
            last_thermal = sample;
          }
        }
      }
      svcSleepThread(10'000'000);
    }
  });
  enabled.store(true, std::memory_order_release);
  REXLOG_INFO("[gh3] audio probe: initialized");
}

void Shutdown() {
  enabled.store(false, std::memory_order_release);
  if (!running.exchange(false, std::memory_order_acq_rel)) return;
  if (worker.joinable()) worker.join();
  close(socket_fd);
  socket_fd = -1;
  socketExit();
  REXLOG_INFO("[gh3] audio probe: {} packets sent, {} send errors, {} queue drops",
              sent.load(std::memory_order_relaxed), send_errors.load(std::memory_order_relaxed),
              queue.dropped());
}

void Observe(const AudioOutBuffer* buffer) {
  if (!enabled.load(std::memory_order_acquire) || !buffer || !buffer->buffer ||
      buffer->data_offset > buffer->buffer_size ||
      buffer->data_size > buffer->buffer_size - buffer->data_offset ||
      buffer->data_size % (2 * sizeof(int16_t))) return;
  const uint64_t frames = buffer->data_size / (2 * sizeof(int16_t));
  if (!frames || frames > kMaxFrames) return;
  const auto* bytes = static_cast<const uint8_t*>(buffer->buffer) + buffer->data_offset;
  if (reinterpret_cast<uintptr_t>(bytes) % alignof(int16_t)) return;
  queue.Push(reinterpret_cast<const int16_t*>(bytes), uint32_t(frames),
             armTicksToNs(armGetSystemTick()));
}
}  // namespace gh3::audio_probe

extern "C" void Gh3ReportThermalSample(float soc, float board) {
  if (soc <= 0.0f || soc > 120.0f || board <= 0.0f || board > 120.0f) return;
  const auto soc_deci = uint32_t(soc * 10.0f + 0.5f);
  const auto board_deci = uint32_t(board * 10.0f + 0.5f);
  gh3::audio_probe::thermal_sample.store(soc_deci | (board_deci << 16), std::memory_order_relaxed);
}

extern "C" Result __real_audoutAppendAudioOutBuffer(AudioOutBuffer* buffer);
extern "C" Result __wrap_audoutAppendAudioOutBuffer(AudioOutBuffer* buffer) {
  const Result result = __real_audoutAppendAudioOutBuffer(buffer);
  if (R_SUCCEEDED(result)) gh3::audio_probe::Observe(buffer);
  return result;
}
