import React from 'react';
import { createRoot } from 'react-dom/client';
import StudyRoom, { StudyRoomAlarmWatcher } from './study-room/StudyRoom.jsx';

const _srRoots = new WeakMap();
function _getSrRoot(el) {
  let root = _srRoots.get(el);
  if (!root) {
    root = createRoot(el);
    _srRoots.set(el, root);
  }
  return root;
}

function mountAlarmWatcher() {
  let host = document.getElementById('pl-sr-alarm-host');
  if (!host) {
    host = document.createElement('div');
    host.id = 'pl-sr-alarm-host';
    document.body.appendChild(host);
  }
  _getSrRoot(host).render(<StudyRoomAlarmWatcher />);
}

window.plStudyRoom = {
  render(hostEl) {
    if (!hostEl) return;
    _getSrRoot(hostEl).render(<StudyRoom />);
  },
  mountAlarmWatcher,
};

if (window.plReact) {
  window.plReact.renderStudyRoom = (hostEl) => window.plStudyRoom.render(hostEl);
}

mountAlarmWatcher();
