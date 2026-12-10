async function withMicPreflight(mediaDevices, startCapture) {
  const permissionStream = await mediaDevices.getUserMedia({ audio: true });
  try {
    return await startCapture();
  } finally {
    permissionStream.getTracks().forEach((track) => track.stop());
  }
}

if (typeof module !== "undefined") {
  module.exports = { withMicPreflight };
}
