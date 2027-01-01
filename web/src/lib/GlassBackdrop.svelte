<!-- 모든 화면이 함께 쓰는 유리판 배경. 끝이 둥근 직선형 판을 왼쪽 위와 오른쪽 아래에 겹쳐 둡니다.
     화면에 고정되고 장식이라 읽기 프로그램과 클릭에서는 빠집니다. 크기는 --u 하나로 함께 줄어듭니다(시안 폭 1448 기준). -->
<div class="glass" aria-hidden="true">
  <div class="corner tl"><i class="p1"></i><i class="p2"></i><i class="p3 thick"></i></div>
  <div class="corner br"><i class="p4"></i><i class="p5"></i><i class="p6 thick"></i></div>
</div>

<style>
  .glass { --u: clamp(0.5px, calc(100vw / 1448), 1.25px); position: fixed; inset: 0; z-index: -1; overflow: hidden; pointer-events: none; }
  .corner { position: absolute; width: 0; height: 0; }
  .tl { left: 0; top: 0; }
  .br { right: 0; bottom: 0; }

  /* 판 하나: x·y는 둥근 끝의 중심(모서리 기준), h는 판의 폭, a는 기울기. 길이는 화면 밖으로 나갑니다. */
  i {
    position: absolute; left: calc((var(--x) - var(--h) / 2) * var(--u)); top: calc((var(--y) - var(--h) / 2) * var(--u));
    width: calc(var(--w) * var(--u)); height: calc(var(--h) * var(--u)); border-radius: 999px;
    transform-origin: calc(var(--h) / 2 * var(--u)) 50%; transform: rotate(var(--a));
    background: linear-gradient(90deg, rgba(119, 136, 153, 0.03), rgba(119, 136, 153, 0.17) 42%, rgba(119, 136, 153, 0.06)), linear-gradient(180deg, rgba(255, 255, 255, 0.34), rgba(226, 233, 242, 0.42));
    box-shadow: inset 0 0 0 1.5px rgba(255, 255, 255, 0.8), inset 0 1px 1px rgba(255, 255, 255, 0.95), 0 0 0 0.5px rgba(119, 136, 153, 0.16), 0 calc(10 * var(--u)) calc(26 * var(--u)) rgba(70, 92, 116, 0.09);
  }
  /* 맨 앞 판: 아래쪽에 유리 두께가 보입니다 */
  .thick {
    box-shadow: inset 0 0 0 1.5px rgba(255, 255, 255, 0.9), inset 0 calc(-6 * var(--u)) 0 rgba(217, 227, 235, 0.95), inset 0 calc(-7.5 * var(--u)) 0 rgba(255, 255, 255, 0.85), 0 0 0 0.5px rgba(119, 136, 153, 0.24), 0 calc(14 * var(--u)) calc(30 * var(--u)) rgba(70, 92, 116, 0.13);
  }

  .p1 { --x: 520; --y: 96; --h: 158; --w: 900; --a: 201deg; }
  .p2 { --x: 24; --y: 246; --h: 156; --w: 900; --a: -31deg; }
  .p3 { --x: 88; --y: 180; --h: 154; --w: 900; --a: -31deg; }

  .p4 { --x: -318; --y: -152; --h: 118; --w: 900; --a: 15deg; }
  .p5 { --x: -120; --y: 10; --h: 190; --w: 900; --a: -31deg; }
  .p6 { --x: -478; --y: 30; --h: 168; --w: 1200; --a: -31deg; }

  /* 좁은 화면: 입력 칸이 화면 폭을 다 써서 판을 모서리 밖으로 밀고 옅게 합니다 */
  @media (max-width: 899px) {
    .tl { transform: translate(-40px, -34px); }
    .br { transform: translate(70px, 50px); }
    .glass { opacity: 0.8; }
  }
  @media (max-width: 640px) {
    .br { transform: translate(90px, 40px); }
    .glass { opacity: 0.7; }
  }
</style>
