// App.jsx
import { useState, useEffect, useRef } from "react";
import axios from "axios";
import "./App.css";

const SCENES = [
  { id: "goal", label: "목표 설정 리뷰" },
  { id: "assignment", label: "업무 부여 시뮬레이션" },
  { id: "midcheck", label: "중간 점검 면담" },
  { id: "review", label: "성과 평가 면담" },
];

const PERSONAS = [
  "하은석 책임",
  "김주연 선임",
  "박인호 책임",
  "오세용 선임",
  "최단희 책임",
  "윤호진 선임",
];

function App() {
  const [scene, setScene] = useState(null);
  const [persona, setPersona] = useState(null);
  const [input, setInput] = useState("");
  const [history, setHistory] = useState([]);
  const [doneScenes, setDoneScenes] = useState([]);
  const [replying, setReplying] = useState(false);
  const [reportTriggered, setReportTriggered] = useState(false);

  const messagesEndRef = useRef(null);

  const backendUrl = "https://tapi-ai-review-backend.onrender.com/chat";


  // 새 메시지가 올 때마다 자동 스크롤
  useEffect(() => {
    if (messagesEndRef.current) {
      messagesEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [history, replying]);

  const handleSelectScene = (id) => {
    setScene(id);
    setHistory([]);
    setReportTriggered(false);
    if (id === "goal") setPersona(null);
  };

  const handleSelectPersona = (name) => {
    setPersona(name);
  };

  const sendMessage = async () => {
    if (!scene || !input.trim()) return;
    if (scene !== "goal" && !persona) {
      alert("이번 장면에서 연습할 팀원 페르소나를 먼저 선택해 주세요.");
      return;
    }

    const userMsg = { role: "user", content: input };

    setReplying(true);
    try {
      const res = await axios.post(backendUrl, {
        scene,
        persona,
        history,
        user_input: input,
        done_scenes: doneScenes,
      });

      setHistory((prev) => [
        ...prev,
        userMsg,
        { role: "assistant", content: res.data.reply },
      ]);
      setInput("");

      if (res.data.finished_scene) {
        setDoneScenes(res.data.updated_done_scenes || doneScenes);
      }
      if (res.data.trigger_report) {
        setReportTriggered(true);
      }
    } catch (e) {
      console.error(e);
      alert("백엔드 호출 중 오류가 발생했습니다. 콘솔 로그를 확인해 주세요.");
    } finally {
      setReplying(false);
    }
  };

  const currentSceneLabel = scene
    ? SCENES.find((s) => s.id === scene)?.label
    : "";

  return (
    <div className="app">
      <header className="app-header">
        <div>
          <h1>Tapi AI Review (Gemini)</h1>
          <p className="app-subtitle">
            신임 부서장/팀장을 위한 성과관리 장면별 대화 연습 코치
          </p>
        </div>
        <div className="app-shortcut">새로 고침 (Ctrl+R)</div>
      </header>

      <div className="layout">
        {/* 왼쪽 패널 */}
        <aside className="sidebar">
          <section className="card">
            <h2 className="card-title">1. 연습할 장면 선택</h2>
            <p className="card-description">
              오늘 연습해보고 싶은 성과관리 장면을 선택해 주세요.
            </p>
            <div className="scene-button-group">
              {SCENES.map((s) => (
                <button
                  key={s.id}
                  onClick={() => handleSelectScene(s.id)}
                  className={
                    "scene-btn" +
                    (scene === s.id ? " active" : "") +
                    (doneScenes.includes(s.id) ? " done" : "")
                  }
                >
                  <span>{s.label}</span>
                  {doneScenes.includes(s.id) && (
                    <span className="scene-badge">완료</span>
                  )}
                </button>
              ))}
            </div>
          </section>

          {scene && scene !== "goal" && (
            <section className="card">
              <h2 className="card-title">2. 팀원 페르소나 선택</h2>
              <p className="card-description">
                이번 장면에서 연습해볼 팀원을 골라 주세요.
              </p>
              <div className="persona-button-group">
                {PERSONAS.map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => handleSelectPersona(p)}
                    className={
                      "persona-btn" + (persona === p ? " active" : "")
                    }
                  >
                    {p}
                  </button>
                ))}
              </div>
            </section>
          )}

          <section className="card">
            <h2 className="card-title">진행 현황</h2>
            <ul className="status-list">
              {SCENES.map((s) => (
                <li key={s.id}>
                  <span>{s.label}</span>
                  <span
                    className={
                      doneScenes.includes(s.id)
                        ? "status-pill done"
                        : "status-pill pending"
                    }
                  >
                    {doneScenes.includes(s.id) ? "완료" : "미완료"}
                  </span>
                </li>
              ))}
            </ul>
          </section>

          {reportTriggered && (
            <section className="card report-card">
              <h2 className="card-title">리포트 준비 완료</h2>
              <p className="card-description">
                네 가지 장면 연습이 모두 끝났습니다.
                <br />
                지금까지의 대화를 기반으로 리더십 리포트를 생성할 수 있습니다.
              </p>
              <button className="primary-btn" type="button">
                (예시) 리포트 생성하기
              </button>
            </section>
          )}
        </aside>

        {/* 오른쪽 채팅 영역 */}
        <main className="chat-panel">
          {!scene && (
            <div className="empty-state">
              <h2>어떤 장면부터 연습해볼까요?</h2>
              <p>
                왼쪽에서 <strong>목표 설정, 업무 부여, 중간 점검, 성과 평가</strong>{" "}
                중 한 가지를 선택하면,
                <br />
                해당 장면에 맞는 학습 리마인드와 시뮬레이션 대화가 시작됩니다.
              </p>
            </div>
          )}

          {scene && (
            <>
              {/* 상단 info bar (sticky 느낌) */}
              <div className="chat-header sticky">
                <div>
                  <div className="chip-row">
                    <span className="chip chip-scene">{currentSceneLabel}</span>
                    {scene !== "goal" && (
                      <span className="chip chip-persona">
                        {persona || "팀원 미선택"}
                      </span>
                    )}
                  </div>
                  <p className="chat-subtitle">
                    팀장님이 실제 현장에서 사용하실 대사를 그대로 입력해 보세요.
                    충분히 대화한 뒤{" "}
                    <strong>“여기까지 정리하자”</strong>라고 입력하면 코치
                    피드백이 제공됩니다.
                  </p>
                </div>
              </div>

              <div className="messages">
                {history.map((m, idx) => (
                  <div
                    key={idx}
                    className={
                      m.role === "user" ? "msg msg-user" : "msg msg-bot"
                    }
                  >
                    <div className="msg-sender">
                      {m.role === "user" ? "팀장" : "시뮬레이터"}
                    </div>
                    <div
                      className={
                        "msg-bubble" +
                        (m.role === "assistant" ? " msg-bubble-assistant" : "")
                      }
                    >
                      {m.content}
                    </div>
                  </div>
                ))}
                {replying && (
                  <div className="msg msg-bot">
                    <div className="msg-sender">시뮬레이터</div>
                    <div className="msg-bubble typing">
                      답변을 생성하고 있습니다…
                    </div>
                  </div>
                )}
                <div ref={messagesEndRef} />
              </div>

              <div className="input-row">
                <input
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) =>
                    e.key === "Enter" && !replying && sendMessage()
                  }
                  placeholder="팀장님 대사를 입력해 보세요..."
                />
                <button
                  onClick={sendMessage}
                  disabled={replying || !input.trim()}
                  className="primary-btn"
                >
                  {replying ? "응답 중..." : "보내기"}
                </button>
              </div>
            </>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
