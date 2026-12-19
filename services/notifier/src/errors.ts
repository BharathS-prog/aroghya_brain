export class ChannelNotConfiguredError extends Error {
  readonly code = "channel_not_configured";

  constructor(channel: string, missing: string[]) {
    super(`${channel} channel is not configured. Missing: ${missing.join(", ")}`);
    this.name = "ChannelNotConfiguredError";
  }
}

export class ChannelDeliveryError extends Error {
  readonly code = "channel_delivery_failed";

  constructor(channel: string, detail: string) {
    super(`${channel} delivery failed: ${detail}`);
    this.name = "ChannelDeliveryError";
  }
}
