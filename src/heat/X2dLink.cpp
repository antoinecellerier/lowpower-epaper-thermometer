#include "HeatConfig.h"
#ifdef USE_HEATER_CONTROL

#include "X2dLink.h"

static const uint8_t SENT_UNKNOWN = 0;
static const uint8_t SENT_OFF = 1;
static const uint8_t SENT_ON = 2;

static int64_t earlier(int64_t a, int64_t b) { return a < b ? a : b; }

// Nothing stored may lie in the future. After a clock restart the true ages are
// unknown; counting from now delays a refresh by at most one interval.
void X2dLink::follow_clock(int64_t now_s)
{
  if (_s.last_burst_s <= now_s)
    return;
  _s.last_burst_s = now_s;
  _s.level_known = 0;
  _s.level_due_s = earlier(_s.level_due_s, now_s + _c.level_delay_s);
  _s.off_since_s = now_s;
  _s.retry_at_s = now_s;
}

RadioResult X2dLink::transmit(PacketRadio &radio, uint8_t type, uint8_t value)
{
  uint8_t msg[X2D_MAX_MESSAGE];
  uint8_t chips[66];
  const size_t msg_len = x2d_message(_c.address, type, &value, 1, msg, sizeof(msg));
  const size_t len = x2d_burst(msg, msg_len, _c.copies, chips, sizeof(chips));
  if (len == 0)
    return RadioResult::BadRequest;
  return radio.send({chips, len, _c.freq_hz, X2D_CHIP_US, _c.power_dbm});
}

bool X2dLink::keepalive_allowed(int64_t at_s, bool want_on) const
{
  return want_on || at_s - _s.off_since_s < _c.silence_s;
}

int64_t X2dLink::next_due(const HeatRequest &request) const
{
  const bool want_on = request.demand == HeatDemand::On;
  if (_s.failures)
    return _s.retry_at_s;
  int64_t next = HEAT_NEVER;
  if (want_on && _s.level_pending)
    next = earlier(next, _s.level_due_s);
  if (!want_on && request.idle && _s.confirm_pending)
    next = earlier(next, _s.off_since_s + _c.confirm_s);
  const int64_t keepalive = _s.last_burst_s + _c.keepalive_s;
  if (keepalive_allowed(keepalive, want_on))
    next = earlier(next, keepalive);
  return next;
}

LinkReport X2dLink::step(int64_t now_s, const HeatRequest &request, PacketRadio &radio)
{
  follow_clock(now_s);

  const bool want_on = request.demand == HeatDemand::On;
  const uint8_t want = want_on ? SENT_ON : SENT_OFF;

  LinkReport r = {false, HeatOrder::None, RadioResult::Ok, 0};
  bool level = false;
  if (_s.sent != want)
    r.order = want_on ? HeatOrder::On : HeatOrder::Off;
  else if (want_on && _s.level_pending && now_s >= _s.level_due_s)
  {
    r.order = HeatOrder::Level;
    level = true;
  }
  else if (!want_on && request.idle && _s.confirm_pending && now_s >= _s.off_since_s + _c.confirm_s)
    r.order = HeatOrder::OffAgain;
  else if (now_s >= _s.last_burst_s + _c.keepalive_s && keepalive_allowed(now_s, want_on))
    r.order = want_on ? HeatOrder::OnKeepAlive : HeatOrder::OffKeepAlive;
  else
  {
    _s.failures = 0; // what failed is no longer wanted
    r.next_s = next_due(request);
    return r;
  }

  // Back off after a failure, but never hold up an order that has changed since.
  if (_s.failures && now_s < _s.retry_at_s && _s.failed_want == want)
  {
    r.next_s = _s.retry_at_s;
    return r;
  }

  r.tried = true;
  r.result = level ? transmit(radio, X2D_TYPE_LEVEL, X2D_LEVEL_COMFORT)
                   : transmit(radio, X2D_TYPE_DEMAND, want_on ? X2D_DEMAND_ON : X2D_DEMAND_OFF);
  _s.last_result = (uint8_t)r.result;

  if (r.result != RadioResult::Ok)
  {
    int32_t wait = _c.retry_s;
    for (uint8_t i = 0; i < _s.failures && wait < _c.retry_max_s; i++)
      wait *= 2;
    if (wait > _c.retry_max_s)
      wait = _c.retry_max_s;
    if (_s.failures < UINT8_MAX)
      _s.failures++;
    _s.failed_want = want;
    // The receiver may hold either order now, so the next one always goes out. A
    // failed repeat changes nothing: both are the same order.
    if (_s.sent != want && radio_may_have_sent(r.result))
      _s.sent = SENT_UNKNOWN;
    _s.retry_at_s = now_s + wait;
    r.next_s = _s.retry_at_s;
    return r;
  }

  _s.failures = 0;
  _s.bursts++;
  _s.last_burst_s = now_s;
  if (level)
  {
    _s.level_pending = 0;
    _s.level_known = 1;
    _s.level_at_s = now_s;
  }
  else if (want_on)
  {
    _s.confirm_pending = 0;
    if (!_s.level_pending && (!_s.level_known || now_s - _s.level_at_s > _c.level_fresh_s))
    {
      _s.level_pending = 1;
      _s.level_due_s = now_s + _c.level_delay_s;
    }
  }
  else if (_s.sent != SENT_OFF)
  {
    _s.off_since_s = now_s;
    _s.confirm_pending = 1;
    _s.level_pending = 0;
  }
  else
    _s.confirm_pending = 0; // any repeat of the "off" confirms it
  if (!level)
    _s.sent = want;

  r.next_s = next_due(request);
  return r;
}

#endif // USE_HEATER_CONTROL
