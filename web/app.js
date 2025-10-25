class VoiceRecorder {
    constructor() {
        this.mediaRecorder = null;
        this.audioChunks = [];
        this.isRecording = false;
        this.apiUrl = 'http://localhost:8000';
    }

    async startRecording() {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            this.mediaRecorder = new MediaRecorder(stream);
            this.audioChunks = [];

            this.mediaRecorder.ondataavailable = (event) => {
                this.audioChunks.push(event.data);
            };

            this.mediaRecorder.onstop = () => {
                this.processRecording();
            };

            this.mediaRecorder.start();
            this.isRecording = true;
            this.updateUI();
        } catch (error) {
            this.showError('마이크 접근 권한이 필요합니다.');
        }
    }

    stopRecording() {
        if (this.mediaRecorder && this.isRecording) {
            this.mediaRecorder.stop();
            this.isRecording = false;
            this.updateUI();
        }
    }

    async processRecording() {
        this.showStatus('음성을 처리 중입니다...');
        
        const audioBlob = new Blob(this.audioChunks, { type: 'audio/wav' });
        const base64Audio = await this.blobToBase64(audioBlob);

        try {
            const response = await fetch(`${this.apiUrl}/voice/infer`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    audio_format: 'wav',
                    bytes: base64Audio,
                    stream: false,
                    top_k: 5
                })
            });

            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }

            const result = await response.json();
            this.displayResult(result);
        } catch (error) {
            this.showError(`오류 발생: ${error.message}`);
        }
    }

    async blobToBase64(blob) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onloadend = () => {
                const base64 = reader.result.split(',')[1];
                resolve(base64);
            };
            reader.onerror = reject;
            reader.readAsDataURL(blob);
        });
    }

    displayResult(result) {
        const transcriptEl = document.getElementById('transcript');
        const replyEl = document.getElementById('reply');
        const audioPlayer = document.getElementById('audioPlayer');
        const resultDiv = document.getElementById('result');

        transcriptEl.textContent = `사용자: ${result.final_transcript}`;
        replyEl.textContent = `AI: ${result.final_reply_text}`;

        // TTS 오디오 재생
        if (result.tts_audio_b64) {
            const audioBlob = this.base64ToBlob(result.tts_audio_b64, 'audio/wav');
            const audioUrl = URL.createObjectURL(audioBlob);
            audioPlayer.src = audioUrl;
        }

        resultDiv.style.display = 'block';
        this.hideStatus();
    }

    base64ToBlob(base64, mimeType) {
        const byteCharacters = atob(base64);
        const byteNumbers = new Array(byteCharacters.length);
        for (let i = 0; i < byteCharacters.length; i++) {
            byteNumbers[i] = byteCharacters.charCodeAt(i);
        }
        const byteArray = new Uint8Array(byteNumbers);
        return new Blob([byteArray], { type: mimeType });
    }

    updateUI() {
        const recordBtn = document.getElementById('recordBtn');
        if (this.isRecording) {
            recordBtn.textContent = '⏹️ 녹음 중지';
            recordBtn.classList.add('recording');
        } else {
            recordBtn.textContent = '🎤 녹음 시작';
            recordBtn.classList.remove('recording');
        }
    }

    showStatus(message) {
        const statusEl = document.getElementById('status');
        statusEl.textContent = message;
        statusEl.style.display = 'block';
        statusEl.className = 'status';
    }

    hideStatus() {
        document.getElementById('status').style.display = 'none';
    }

    showError(message) {
        const statusEl = document.getElementById('status');
        statusEl.textContent = message;
        statusEl.style.display = 'block';
        statusEl.className = 'status error';
    }
}

// 앱 초기화
document.addEventListener('DOMContentLoaded', () => {
    const recorder = new VoiceRecorder();
    const recordBtn = document.getElementById('recordBtn');

    recordBtn.addEventListener('click', () => {
        if (recorder.isRecording) {
            recorder.stopRecording();
        } else {
            recorder.startRecording();
        }
    });
});
