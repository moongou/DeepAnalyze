# Welcome to Contribution
> We welcome all forms of contributions, and merged PRs will be listed as contributors.

## Contribution on Code and Model

- We welcome all forms of contributions on 观雨's code and model, such as Docker packaging, 观雨 model conversion and quantization, and submitting 观雨 workflows based on closed-source LLMs.
- You can submit a pull request directly.

## Contribution on Case Study

- We also especially encourage you to share your use cases and feedback when using 观雨; these are extremely valuable for helping us improve 观雨.
- You can place your use cases in a new folder under [`.example/`](https://github.com/moongou/DeepAnalyze/tree/main/example/). We recommend following the folder structure of [`.example/analysis_on_student_loan/`](https://github.com/moongou/DeepAnalyze/tree/main/example/analysis_on_student_loan), which includes three parts:
    - `data/`: stores the uploaded files
    - `prompt.txt`: input instructions
    - `README.md`: documentation. We suggest including the input, 观雨’s output, outputs from other closed-source LLMs (optional), and your evaluation/comments of the case.
- 观雨 only has 8B parameters, so we also welcome examples where 观雨 performs slightly worse than the closed-source LLMs — this will help us improve 观雨.