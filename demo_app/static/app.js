const form = document.getElementById("generation-form");
const submitButton = document.getElementById("submit-button");
const statusMessage = document.getElementById("status-message");
const ttftValue = document.getElementById("ttft-value");
const totalTimeValue = document.getElementById("total-time-value");
const chunkCountValue = document.getElementById("chunk-count-value");
const audioPlayer = document.getElementById("audio-player");

let audioContext;
let nextPlaybackTime = 0;

function formatSeconds(value) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "-";
  }

  return `${value.toFixed(3)} s`;
}

function resetUi() {
  statusMessage.textContent = "Preparing request...";
  ttftValue.textContent = "-";
  totalTimeValue.textContent = "-";
  chunkCountValue.textContent = "0";
  nextPlaybackTime = 0;
  audioPlayer.removeAttribute("src");
  audioPlayer.load();
}

function setBusy(isBusy) {
  submitButton.disabled = isBusy;
  submitButton.textContent = isBusy ? "Generating..." : "Start Streaming Generation";
}

async function ensureAudioContext() {
  if (!audioContext) {
    audioContext = new AudioContext();
  }

  if (audioContext.state === "suspended") {
    await audioContext.resume();
  }
}

function decodeBase64ToFloat32(base64Payload) {
  const binaryString = window.atob(base64Payload);
  const bytes = new Uint8Array(binaryString.length);

  for (let index = 0; index < binaryString.length; index += 1) {
    bytes[index] = binaryString.charCodeAt(index);
  }

  return new Float32Array(bytes.buffer);
}

function scheduleAudioChunk(base64Payload, sampleRate) {
  if (!audioContext) {
    return;
  }

  const pcmSamples = decodeBase64ToFloat32(base64Payload);
  const audioBuffer = audioContext.createBuffer(1, pcmSamples.length, sampleRate);
  audioBuffer.copyToChannel(pcmSamples, 0);

  const source = audioContext.createBufferSource();
  source.buffer = audioBuffer;
  source.connect(audioContext.destination);

  const startTime = Math.max(audioContext.currentTime, nextPlaybackTime);
  source.start(startTime);
  nextPlaybackTime = startTime + audioBuffer.duration;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const audioFile = document.getElementById("audio-prompt").files[0];
  if (!audioFile) {
    statusMessage.textContent = "Select a reference audio file first.";
    return;
  }

  resetUi();
  setBusy(true);

  const abortController = new AbortController();

  try {
    await ensureAudioContext();

    const formData = new FormData();
    formData.set("text", document.getElementById("text").value.trim());
    formData.set("audio_prompt", audioFile);
    formData.set("chunk_size", String(Number(document.getElementById("chunk-size").value)));
    formData.set("exaggeration", String(Number(document.getElementById("exaggeration").value)));
    formData.set("cfg_weight", String(Number(document.getElementById("cfg-weight").value)));
    formData.set("temperature", String(Number(document.getElementById("temperature").value)));

    statusMessage.textContent = "Request sent. Waiting for the model...";

    const response = await fetch("/api/generate", {
      method: "POST",
      body: formData,
      signal: abortController.signal,
    });

    if (!response.ok) {
      const errorText = await response.text();
      throw new Error(errorText || "Streaming request failed.");
    }

    if (!response.body) {
      throw new Error("Streaming response body is not available in this browser.");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let pendingText = "";

    while (true) {
      const { done, value } = await reader.read();
      pendingText += decoder.decode(value || new Uint8Array(), { stream: !done });

      const lines = pendingText.split("\n");
      pendingText = lines.pop() || "";

      for (const line of lines) {
        if (!line.trim()) {
          continue;
        }

        const eventData = JSON.parse(line);

        if (typeof eventData.chunks_generated === "number") {
          chunkCountValue.textContent = String(eventData.chunks_generated);
        }

        switch (eventData.type) {
          case "status":
            statusMessage.textContent = eventData.message;
            break;
          case "metrics":
            ttftValue.textContent = formatSeconds(eventData.ttft_seconds);
            statusMessage.textContent = "First streamed chunk received. Starting playback...";
            break;
          case "audio_chunk":
            scheduleAudioChunk(eventData.audio_chunk_base64, eventData.sample_rate);
            statusMessage.textContent = `Playing streamed chunk ${eventData.chunks_generated}...`;
            break;
          case "complete":
            ttftValue.textContent = formatSeconds(eventData.ttft_seconds);
            totalTimeValue.textContent = formatSeconds(eventData.full_generation_seconds);
            audioPlayer.src = `data:audio/wav;base64,${eventData.audio_base64}`;
            audioPlayer.load();
            statusMessage.textContent = "Streaming generation finished.";
            break;
          case "error":
            throw new Error(String(eventData.message));
          default:
            statusMessage.textContent = "Received an unknown event from the server.";
        }
      }

      if (done) {
        break;
      }
    }

    if (pendingText.trim()) {
      const eventData = JSON.parse(pendingText);
      if (eventData.type === "complete") {
        ttftValue.textContent = formatSeconds(eventData.ttft_seconds);
        totalTimeValue.textContent = formatSeconds(eventData.full_generation_seconds);
        audioPlayer.src = `data:audio/wav;base64,${eventData.audio_base64}`;
        audioPlayer.load();
        statusMessage.textContent = "Streaming generation finished.";
      }
    }
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    statusMessage.textContent = `Error: ${message}`;
  } finally {
    abortController.abort();
    setBusy(false);
  }
});
