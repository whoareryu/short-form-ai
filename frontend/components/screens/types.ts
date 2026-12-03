import type { Project } from "@/contracts/editing";

/** /projects/[id]의 상태별 화면이 받는 값. 헤더는 ProjectView가 그리고, 화면은 <main id="main">부터 그린다. */
export type ScreenProps = {
  project: Project;
  /** 서버가 돌려준 새 프로젝트로 바꾼다. status가 바뀌면 다른 화면으로 넘어간다. */
  onChange: (project: Project) => void;
};
