self.addEventListener("push",event=>{
  if(!event.data)return;
  const message=event.data.json();
  event.waitUntil(self.registration.showNotification("Kawan reminder",{body:message.title,tag:"kawan-"+message.id}));
});
self.addEventListener("notificationclick",event=>{
  event.notification.close();
  event.waitUntil(clients.openWindow("/#reminders"));
});
