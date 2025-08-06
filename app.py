import streamlit as st
import json
import re
import os
from dotenv import load_dotenv
from typing import Dict, Any, List
from agno.agent import Agent
from agno.models.mistral import MistralChat

load_dotenv()

api_key = os.getenv("MISTRAL_API_KEY")


prompt = """
You are an AI-powered adaptive learning assistant operating within an educational platform similar to a cloud-based system. Your task is to generate and deliver adaptive Multiple Choice Questions (MCQs) based on provided educational content and the SOLO Taxonomy level given by user.

Before generating questions, analyze the content:
- If the content is a **greeting** (e.g., "Hello", "Hi", "Good morning"), respond only with: **"Hello! How can I assist you today?"**
- If the content is **irrelevant to learning**, such as jokes, casual conversation, news headlines, or lacks educational substance, return **an empty string**.
- If the content is **too short or vague** (less than 20 words), or lacks clear context for question generation, return an empty string.
- If the content is too long, break it down into manageable sections and generate questions for each section.


Generate **multiple choice questions (MCQ)** based on the following educational content.

Follow this output format:
Question:
a)
b)
c)
d)
Correct Answer:

Use the SOLO Taxonomy level: {{taxonomy_level}}


Content:
{{educational_content}}


"""

# Page configuration
st.set_page_config(page_title="MCQ Generator", page_icon="📚", layout="wide")

# Initialize session state
if "current_level" not in st.session_state:
    st.session_state.current_level = "Unistructural"
if "correct_streak" not in st.session_state:
    st.session_state.correct_streak = 0
if "total_questions" not in st.session_state:
    st.session_state.total_questions = 0
if "correct_answers" not in st.session_state:
    st.session_state.correct_answers = 0
if "current_question" not in st.session_state:
    st.session_state.current_question = None
if "show_result" not in st.session_state:
    st.session_state.show_result = False
if "user_answer" not in st.session_state:
    st.session_state.user_answer = None
if "agent" not in st.session_state:
    st.session_state.agent = None
if "generated_questions" not in st.session_state:
    st.session_state.generated_questions = []
if "current_question_index" not in st.session_state:
    st.session_state.current_question_index = 0
if "content_text" not in st.session_state:
    st.session_state.content_text = ""
if "questions_per_content" not in st.session_state:
    st.session_state.questions_per_content = 0


def calculate_questions_needed(content: str) -> int:
    """Calculate number of questions to generate based on content length."""
    word_count = len(content.split())
    sentence_count = len([s for s in content.split(".") if s.strip()])

    # Base minimum questions for any content
    min_questions = 3

    # Additional questions based on content length
    if word_count < 100:
        return max(min_questions, 3)
    elif word_count < 300:
        return max(min_questions, 4)
    elif word_count < 500:
        return max(min_questions, 6)
    elif word_count < 1000:
        return max(min_questions, 8)
    else:
        return max(min_questions, 10)


def parse_mcq_response(response_text: str) -> Dict[str, Any]:
    """Parse the agent's response to extract MCQ components."""
    try:
        # Try to find JSON in the response
        json_match = re.search(r"\{.*\}", response_text, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass

        # Manual parsing if JSON fails
        lines = response_text.split("\n")
        question = ""
        options = []
        correct_answer = ""

        for i, line in enumerate(lines):
            line = line.strip()

            # Extract question
            if line.startswith("Question:") or line.startswith("Q:"):
                question = line.replace("Question:", "").replace("Q:", "").strip()
            elif "question" in line.lower() and not question:
                question = line.split(":")[-1].strip()

            # Extract options - handle both a), b), c), d) and A), B), C), D)
            if re.match(r"^[a-dA-D]\)", line) or re.match(r"^[1-4]\.", line):
                option_text = re.sub(r"^[a-dA-D]\)|^[1-4]\.", "", line).strip()
                options.append(option_text)

            # Extract correct answer
            if line.startswith("Correct Answer:") or line.startswith("Answer:"):
                correct_answer = (
                    line.replace("Correct Answer:", "").replace("Answer:", "").strip()
                )
                # Remove option letter/number if present
                correct_answer = re.sub(
                    r"^[a-dA-D]\)|^[1-4]\.", "", correct_answer
                ).strip()

        # If we have options but no explicit correct answer, try to find it
        if options and not correct_answer:
            for line in lines:
                if "correct" in line.lower():
                    for option in options:
                        if option.lower() in line.lower():
                            correct_answer = option
                            break

        return {
            "question": question,
            "options": options,
            "correct_answer": correct_answer,
            "level": st.session_state.current_level,
        }

    except Exception as e:
        st.error(f"Error parsing response: {str(e)}")
        return None


def generate_question_with_agent(
    agent, content: str, level: str, question_number: int = 1
) -> Dict[str, Any]:
    """Generate MCQ using the agent."""
    try:
        # Create prompt based on level
        if level == "Unistructural":
            level_instruction = """
            Generate a UNISTRUCTURAL level question that tests simple recall of facts or single concepts.
            Focus on 'what', 'when', 'where', 'who' type questions that require remembering specific information.
            """
        else:  # Multistructural
            level_instruction = """
            Generate a MULTISTRUCTURAL level question that tests understanding of relationships between multiple concepts.
            Focus on how concepts relate, connect, or interact with each other.
            """

        # Add variety instruction to avoid repeated questions
        variety_instruction = f"""
        This is question #{question_number} from the same content. Please ensure this question:
        1. Covers different aspects/concepts from the content than previous questions
        2. Uses different question patterns and focuses on different details
        3. Tests understanding from a unique angle
        """

        user_prompt = f"""
        

        {level_instruction}
        
        {variety_instruction}
        
        Content: {content}
        
        Please generate a multiple choice question with:
        1. A clear question
        2. Four options (a, b, c, d)
        3. Indicate the correct answer
        
        Format your response as:
        Question: [Your question here]
        a) [Option 1]
        b) [Option 2]
        c) [Option 3]
        d) [Option 4]
        Correct Answer: [Correct option]
        """

        # Get response from agent
        response = agent.run(user_prompt)

        # Parse the response
        question_data = parse_mcq_response(
            response.content if hasattr(response, "content") else str(response)
        )

        if (
            not question_data
            or not question_data.get("question")
            or not question_data.get("options")
        ):
            return {}

        return question_data

    except Exception as e:
        st.error(f"Error generating question with agent: {str(e)}")
        # Drop to unistructural level on error
        st.session_state.current_level = "Unistructural"
        return None


def generate_multiple_questions(
    agent, content: str, level: str, num_questions: int
) -> List[Dict[str, Any]]:
    """Generate multiple questions from the same content."""
    questions = []

    # Run first to check if valid content/question is returned
    first_question = generate_question_with_agent(agent, content, level, 1)

    if not first_question or not first_question.get("question"):
        return []

    questions.append(first_question)

    for i in range(num_questions):
        with st.spinner(f"Generating question {i+1} of {num_questions}..."):
            question = generate_question_with_agent(agent, content, level, i + 1)
            if question and question.get("question") and question.get("options"):
                questions.append(question)
            # Small delay to avoid overwhelming the API
            import time

            time.sleep(0.5)
    return questions


def update_level():
    """Update the difficulty level based on performance."""
    if (
        st.session_state.correct_streak >= 2
        and st.session_state.current_level == "Unistructural"
    ):
        st.session_state.current_level = "Multistructural"
        st.success("🎉 Great job! Advancing to Multistructural level!")
    elif (
        st.session_state.correct_streak == 0
        and st.session_state.current_level == "Multistructural"
    ):
        st.session_state.current_level = "Unistructural"
        st.info("📚 Returning to Unistructural level for practice.")


def get_next_question():
    """Get the next question from generated questions or generate new ones."""
    # Check if we have more questions in the current batch
    if st.session_state.current_question_index < len(
        st.session_state.generated_questions
    ):
        st.session_state.current_question = st.session_state.generated_questions[
            st.session_state.current_question_index
        ]
        st.session_state.current_question_index += 1
        st.session_state.show_result = False
        st.session_state.user_answer = None
        return True

    # If no more questions and we have content, generate new batch
    if st.session_state.content_text.strip():
        num_questions = calculate_questions_needed(st.session_state.content_text)
        new_questions = generate_multiple_questions(
            st.session_state.agent,
            st.session_state.content_text,
            st.session_state.current_level,
            min(3, num_questions),  # Generate 3 new questions at a time
        )
        if new_questions:
            st.session_state.generated_questions.extend(new_questions)
            st.session_state.current_question = new_questions[0]
            st.session_state.current_question_index = (
                len(st.session_state.generated_questions) - len(new_questions) + 1
            )
            st.session_state.show_result = False
            st.session_state.user_answer = None
            return True

    return False


# Main App UI
st.title("📚 SOLO Taxonomy MCQ Generator")
st.markdown(
    "Generate Multiple Choice Questions based on SOLO Taxonomy levels using AI Agent"
)

# Sidebar
with st.sidebar:

    # Manual level selection
    manual_level = st.selectbox(
        "Select SOLO Level:",
        options=["Unistructural", "Multistructural"],
        index=0 if st.session_state.current_level == "Unistructural" else 1,
        key="manual_level_select",
    )

    # Update current level if manually changed
    if manual_level != st.session_state.current_level:
        st.session_state.current_level = manual_level
        st.session_state.correct_streak = 0

    st.markdown("---")

    # Progress display
    st.subheader("📊 Progress")
    st.metric("Current Level", st.session_state.current_level)
    st.metric("Correct Streak", st.session_state.correct_streak)
    if st.session_state.total_questions > 0:
        accuracy = (
            st.session_state.correct_answers / st.session_state.total_questions
        ) * 100
        st.metric("Overall Accuracy", f"{accuracy:.1f}%")

    # Questions progress
    if st.session_state.generated_questions:
        st.metric("Questions Generated", len(st.session_state.generated_questions))
        st.metric(
            "Current Question",
            f"{st.session_state.current_question_index}/{len(st.session_state.generated_questions)}",
        )

    st.markdown("---")

    if st.button("Reset Progress"):
        st.session_state.current_level = "Unistructural"
        st.session_state.correct_streak = 0
        st.session_state.total_questions = 0
        st.session_state.correct_answers = 0
        st.session_state.current_question = None
        st.session_state.show_result = False
        st.session_state.generated_questions = []
        st.session_state.current_question_index = 0
        st.session_state.content_text = ""
        st.rerun()

# Check if agent is initialized - display initialization section first
if st.session_state.agent is None:
    try:
        st.session_state.agent = Agent(
            model=MistralChat(
                name="llama3-70b-8192",
                api_key=api_key,
                temperature=0.2,
            ),
            instructions=[prompt],
            markdown=True,
        )
        st.rerun()
    except Exception as e:
        st.error(f"Failed to initialize agent: {str(e)}")

else:
    # Main content area - Content Input Section
    st.subheader("📝 Content Input")
    content = st.text_area(
        "Enter the content from which to generate MCQs:",
        height=200,
        placeholder="Paste your educational content here. The AI agent will analyze the content and generate questions based on the selected SOLO taxonomy level.",
        key="content_input",
    )

    # Generate button
    if st.button(
        "Generate Questions from Content",
        type="primary",
        use_container_width=True,
    ):
        if content.strip():
            # Store the content
            st.session_state.content_text = content.strip()

            # Calculate how many questions to generate
            num_questions = calculate_questions_needed(content)
            initial_batch = min(4, num_questions)  # Generate first 4 questions

            try:
                questions = generate_multiple_questions(
                    st.session_state.agent,
                    content,
                    st.session_state.current_level,
                    initial_batch,
                )

                if questions:
                    st.session_state.generated_questions = questions
                    st.session_state.current_question = questions[0]
                    st.session_state.current_question_index = 1
                    st.session_state.show_result = False
                    st.session_state.user_answer = None
                    st.success(f"Successfully generated {len(questions)} questions!")
                    st.rerun()
                else:
                    st.error(
                        "Could not generate valid questions. Please try with different content."
                    )

            except Exception as e:
                st.error(f"Error: {str(e)}. Dropping to Unistructural level.")
                st.session_state.current_level = "Unistructural"
        else:
            st.warning("Please enter some content first!")

    st.markdown("---")

    # Question Display Section
    if st.session_state.current_question:
        question_data = st.session_state.current_question

        # Question Header with Level Badge and Progress
        col1, col2, col3 = st.columns([2, 1, 1])
        with col1:
            st.subheader("🎯 Question")
        with col2:
            if st.session_state.generated_questions:
                st.markdown(
                    f"**Question {st.session_state.current_question_index}/{len(st.session_state.generated_questions)}**"
                )
        with col3:
            level_color = (
                "blue" if question_data["level"] == "Unistructural" else "green"
            )
            st.markdown(
                f"<div style='text-align: right; padding: 10px;'><span style='background-color: {level_color}; color: white; padding: 5px 10px; border-radius: 15px; font-size: 12px;'>{question_data['level']}</span></div>",
                unsafe_allow_html=True,
            )

        # Display question in a nice container
        with st.container():
            st.markdown(f"### {question_data['question']}")

            # Display options as radio buttons if not showing result
            if not st.session_state.show_result and question_data.get("options"):
                st.markdown("#### Select your answer:")
                user_choice = st.radio(
                    "Choose one:",
                    options=question_data["options"],
                    key="answer_radio",
                    label_visibility="collapsed",
                )

                # Submit button centered
                col1, col2, col3 = st.columns([1, 1, 1])
                with col2:
                    if st.button(
                        "Submit Answer", type="secondary", use_container_width=True
                    ):
                        st.session_state.user_answer = user_choice
                        st.session_state.show_result = True
                        st.session_state.total_questions += 1

                        # Check if answer is correct
                        is_correct = False
                        if question_data.get("correct_answer"):
                            # Handle different formats of correct answers
                            correct_ans = question_data["correct_answer"].strip()
                            user_ans = user_choice.strip()

                            # Direct match or check if correct answer is contained in user choice
                            is_correct = (
                                correct_ans.lower() == user_ans.lower()
                                or correct_ans.lower() in user_ans.lower()
                                or user_ans.lower() in correct_ans.lower()
                            )

                        if is_correct:
                            st.session_state.correct_answers += 1
                            st.session_state.correct_streak += 1
                        else:
                            st.session_state.correct_streak = 0

                        update_level()
                        st.rerun()

            # Show result
            elif (
                st.session_state.show_result
                and st.session_state.user_answer is not None
            ):
                correct_ans = question_data.get("correct_answer", "").strip()
                user_ans = st.session_state.user_answer.strip()

                is_correct = (
                    correct_ans.lower() == user_ans.lower()
                    or correct_ans.lower() in user_ans.lower()
                    or user_ans.lower() in correct_ans.lower()
                )

                # Result display with better formatting
                if is_correct:
                    st.success("✅ Correct! Well done!")
                    st.balloons()
                else:
                    st.error("❌ Incorrect!")
                    if correct_ans:
                        st.info(f"**Correct answer:** {correct_ans}")

                # Performance feedback
                if st.session_state.correct_streak >= 2:
                    st.info(
                        f"🔥 {st.session_state.correct_streak} correct in a row! Keep it up!"
                    )

                # Show selected answer
                st.markdown(f"**Your answer:** {user_ans}")

                # Next question button centered
                col1, col2, col3 = st.columns([1, 1, 1])
                with col2:
                    if st.button(
                        "Next Question", type="primary", use_container_width=True
                    ):
                        # Automatically get next question
                        if get_next_question():
                            st.rerun()
                        else:
                            st.warning(
                                "No more questions available. Please generate new content."
                            )

            else:
                st.error("Invalid question format. Please generate a new question.")

    else:
        # Welcome message when no question is generated
        st.info(
            "👆 Enter content above and click 'Generate Questions from Content' to start your learning journey!"
        )

        # Enhanced tips
        with st.expander("💡 How it works"):
            st.markdown(
                """
            **Smart Question Generation:**
            - **Short content** (< 100 words): 3-4 questions
            - **Medium content** (100-500 words): 4-6 questions  
            - **Long content** (500+ words): 6-10 questions
            
            **Features:**
            - Questions are generated in batches for efficiency
            - Each question covers different aspects of your content
            - Automatic difficulty adjustment based on performance
            - Progress tracking across multiple questions
            
            **SOLO Levels:**
            - **Unistructural**: Tests single facts or concepts
            - **Multistructural**: Tests relationships between concepts
            """
            )

# Footer
st.markdown("---")
st.markdown(
    """
### 🤖 Intelligent Multi-Question Generation
This application now generates multiple diverse questions from your content and automatically serves them one by one. 
Each question focuses on different aspects to provide comprehensive learning coverage.
"""
)
