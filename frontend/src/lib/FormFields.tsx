import {forwardRef,useId,type InputHTMLAttributes,type SelectHTMLAttributes,type TextareaHTMLAttributes} from 'react';

// Each mounted control owns a stable ID, including map rows and repeated panels.
// Explicit IDs are retained for label htmlFor and existing keyboard shortcuts.
export const FormInput=forwardRef<HTMLInputElement,InputHTMLAttributes<HTMLInputElement>>(function FormInput({id,name,...props},ref){
 const generated='mp-field-'+useId().replaceAll(':','');
 return <input {...props} id={id||generated} name={name||id||generated} ref={ref}/>;
});
export const FormSelect=forwardRef<HTMLSelectElement,SelectHTMLAttributes<HTMLSelectElement>>(function FormSelect({id,name,...props},ref){
 const generated='mp-field-'+useId().replaceAll(':','');
 return <select {...props} id={id||generated} name={name||id||generated} ref={ref}/>;
});
export const FormTextarea=forwardRef<HTMLTextAreaElement,TextareaHTMLAttributes<HTMLTextAreaElement>>(function FormTextarea({id,name,...props},ref){
 const generated='mp-field-'+useId().replaceAll(':','');
 return <textarea {...props} id={id||generated} name={name||id||generated} ref={ref}/>;
});
