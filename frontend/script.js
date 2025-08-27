const usernameInput = document.getElementById('username');
const passwordInput = document.getElementById('password');
const signupBtn = document.getElementById('signup-btn');
const loginBtn = document.getElementById('login-btn');
const authSection = document.querySelector('.auth-section');
const chatSection = document.querySelector('.chat-section');

const csvUpload = document.getElementById('csv-upload');
const uploadBtn = document.getElementById('upload-btn');
const chatWindow = document.getElementById('chat-window');
const userInput = document.getElementById('user-input');
const sendBtn = document.getElementById('send-btn');

// New elements for chat sessions
const newChatBtn = document.getElementById('new-chat-btn');
const sessionList = document.getElementById('session-list');

let token = null;
let activeSessionId = null;
let activeSessionName = null;

// Function to display messages in chat window
function displayMessage(sender, message) {
    const messageDiv = document.createElement('div');
    messageDiv.classList.add('message', `${sender}-message`);
    messageDiv.textContent = message;
    chatWindow.appendChild(messageDiv);
    chatWindow.scrollTop = chatWindow.scrollHeight;
}

// Function to load chat sessions
async function loadChatSessions() {
    try {
        const response = await fetch('http://127.0.0.1:5000/chat_sessions', {
            method: 'GET',
            headers: {
                'Authorization': `Bearer ${token}`,
            },
        });
        const sessions = await response.json();

        if (response.ok) {
            sessionList.innerHTML = ''; // Clear existing list
            sessions.forEach(session => {
                const li = document.createElement('li');
                li.textContent = session.name;
                li.dataset.sessionId = session.id;
                li.addEventListener('click', () => selectChatSession(session.id, session.name));
                sessionList.appendChild(li);
            });

            // Select the first session or prompt to create a new one
            if (sessions.length > 0) {
                selectChatSession(sessions[0].id, sessions[0].name);
            } else {
                displayMessage('bot', 'Welcome! Create a new chat session to get started.');
            }

        } else {
            displayMessage('bot', `Error loading sessions: ${sessions.message || response.statusText}`);
        }
    } catch (error) {
        displayMessage('bot', `Network error loading sessions: ${error.message}`);
    }
}

// Function to select a chat session and load its history
async function selectChatSession(sessionId, sessionName) {
    activeSessionId = sessionId;
    activeSessionName = sessionName;
    document.querySelectorAll('.session-list li').forEach(li => {
        li.classList.remove('active');
        if (parseInt(li.dataset.sessionId) === sessionId) {
            li.classList.add('active');
        }
    });
    chatWindow.innerHTML = ''; // Clear current chat
    displayMessage('bot', `Switched to session: ${sessionName}`);

    try {
        const historyResponse = await fetch(`http://127.0.0.1:5000/history/${activeSessionId}`, {
            method: 'GET',
            headers: {
                'Authorization': `Bearer ${token}`,
            },
        });
        const chatHistory = await historyResponse.json();

        if (historyResponse.ok) {
            chatHistory.forEach(chat => {
                displayMessage(chat.sender, chat.message);
                if (chat.image_url) {
                    const imageDiv = document.createElement('div');
                    imageDiv.classList.add('message', 'bot-message');
                    const img = document.createElement('img');
                    img.src = `http://127.0.0.1:5000/images/${chat.image_url}`;
                    img.alt = "Chatbot generated graph";
                    img.style.maxWidth = '100%';
                    imageDiv.appendChild(img);
                    chatWindow.appendChild(imageDiv);
                    chatWindow.scrollTop = chatWindow.scrollHeight;
                }
            });
        } else {
            displayMessage('bot', `Error fetching history: ${chatHistory.message || historyResponse.statusText}`);
        }
    } catch (error) {
        displayMessage('bot', `Network error fetching history: ${error.message}`);
    }
}

// Function to create a new chat session
newChatBtn.addEventListener('click', async () => {
    const sessionName = prompt("Enter a name for the new chat session:");
    if (sessionName) {
        try {
            const response = await fetch('http://127.0.0.1:5000/new_chat_session', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`,
                },
                body: JSON.stringify({ name: sessionName }),
            });
            const data = await response.json();

            if (response.ok) {
                displayMessage('bot', data.message);
                loadChatSessions(); // Reload sessions to show the new one
            } else {
                displayMessage('bot', `Error creating session: ${data.message || response.statusText}`);
            }
        } catch (error) {
            displayMessage('bot', `Network error creating session: ${error.message}`);
        }
    }
});

// Authentication
signupBtn.addEventListener('click', async () => {
    const username = usernameInput.value;
    const password = passwordInput.value;
    try {
        const response = await fetch('http://127.0.0.1:5000/signup', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({ username, password }),
        });
        const data = await response.json();
        if (response.ok) {
            displayMessage('bot', data.message);
        } else {
            displayMessage('bot', `Error: ${data.message}`);
        }
    } catch (error) {
        displayMessage('bot', `Network error: ${error.message}`);
    }
});

loginBtn.addEventListener('click', async () => {
    const username = usernameInput.value;
    const password = passwordInput.value;
    try {
        const response = await fetch('http://127.0.0.1:5000/login', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({ username, password }),
        });
        const data = await response.json();
        if (response.ok) {
            token = data.access_token;
            displayMessage('bot', 'Login successful!');
            authSection.style.display = 'none';
            chatSection.style.display = 'block';
            loadChatSessions(); // Load sessions after login

        } else {
            displayMessage('bot', `Error: ${data.message}`);
        }
    } catch (error) {
        displayMessage('bot', `Network error: ${error.message}`);
    }
});

// CSV Upload
uploadBtn.addEventListener('click', async () => {
    const file = csvUpload.files[0];
    if (!file) {
        displayMessage('bot', 'Please select a CSV file to upload.');
        return;
    }
    if (!activeSessionId) {
        displayMessage('bot', 'Please select or create a chat session before uploading a file.');
        return;
    }
    displayMessage('user', `Uploading file: ${file.name} to session ${activeSessionName}`);

    const formData = new FormData();
    formData.append('file', file);
    formData.append('session_id', activeSessionId); // Include session_id

    try {
        const response = await fetch('http://127.0.0.1:5000/upload', {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${token}`,
            },
            body: formData,
        });
        const data = await response.json();
        if (response.ok) {
            displayMessage('bot', `Upload successful: ${data.message}`);
        } else {
            displayMessage('bot', `Upload failed: ${data.message || response.statusText || 'Unknown error'}`);
        }
    } catch (error) {
        displayMessage('bot', `Network error: ${error.message}`);
    }
});

// Chat functionality
sendBtn.addEventListener('click', async () => {
    const message = userInput.value.trim();
    if (message) {
        if (!activeSessionId) {
            displayMessage('bot', 'Please select or create a chat session before sending a message.');
            return;
        }
        displayMessage('user', message);
        userInput.value = '';
        
        try {
            const response = await fetch('http://127.0.0.1:5000/ask', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${token}`,
                },
                body: JSON.stringify({ query: message, session_id: activeSessionId }), // Include session_id
            });
            const data = await response.json();
            if (response.ok) {
                displayMessage('bot', data.answer);
                if (data.image_url) {
                    const imageDiv = document.createElement('div');
                    imageDiv.classList.add('message', 'bot-message');
                    const img = document.createElement('img');
                    img.src = `http://127.0.0.1:5000/images/${data.image_url}`;
                    img.alt = "Chatbot generated graph";
                    img.style.maxWidth = '100%';
                    imageDiv.appendChild(img);
                    chatWindow.appendChild(imageDiv);
                    chatWindow.scrollTop = chatWindow.scrollHeight;
                }
            } else {
                displayMessage('bot', `Error: ${data.message}`);
            }
        } catch (error) {
            displayMessage('bot', `Network error: ${error.message}`);
        }
    }
});

userInput.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') {
        sendBtn.click();
    }
});
